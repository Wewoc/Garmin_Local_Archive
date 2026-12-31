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
               "garmin/garmin_density.py",
               # v1.7.9.7 (P6c-1): die Sperre gegen zwei Personal-Läufe, nur Standardbibliothek (msvcrt in der Funktion)
               "garmin/garmin_personal_lock.py"]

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
check("garmin_personal_writer.py: import_day_file, import_empty_answers und describe_container_path existieren (P4b)",
      {"import_day_file", "import_empty_answers", "describe_container_path"} <= _pwri_funcs)
check("garmin_personal_writer.py: force_write_day und restore_personal_day_file existieren (P5a) und tragen kein eigenes force-Argument",
      {"force_write_day", "restore_personal_day_file"} <= _pwri_funcs
      and not [a.arg for n in _pwri_tree.body if isinstance(n, ast.FunctionDef) and n.name in ("force_write_day", "restore_personal_day_file")
               for a in n.args.args + n.args.kwonlyargs if a.arg == "force"])
check("garmin_personal_writer.py: force_write_day und restore_personal_day_file stehen als Marker im Build-Manifest (SCRIPT_SIGNATURES_BASE, P5a)",
      {"def force_write_day", "def restore_personal_day_file"} <= set(build_manifest.SCRIPT_SIGNATURES_BASE.get("garmin/garmin_personal_writer.py", [])))
_pwri_check_store = [n for n in _pwri_tree.body if isinstance(n, ast.FunctionDef) and n.name == "check_store"]
_PWRI_WRITE_NAMES = {"write_day", "_write_atomic", "_write_empty", "record_empty_answer", "reset_empty_answer",
                     "import_day_file", "import_empty_answers", "force_write_day", "restore_personal_day_file"}
_PWRI_WRITE_ATTRS = {"write_text", "write_bytes", "unlink", "mkdir", "replace", "rename", "touch"}
check("garmin_personal_writer.py: check_store existiert (P4d-2) und liest nur: kein Schreib-, Zähler- oder Importaufruf, kein write_text, write_bytes, unlink, mkdir, replace",
      len(_pwri_check_store) == 1
      and not [c for c in ast.walk(_pwri_check_store[0]) if isinstance(c, ast.Call)
               and ((isinstance(c.func, ast.Name) and c.func.id in _PWRI_WRITE_NAMES)
                    or (isinstance(c.func, ast.Attribute) and c.func.attr in _PWRI_WRITE_ATTRS))])

_PWRI_LENIENT = {"list_days", "list_source_days", "glob", "rglob", "iterdir"}
_pwri_called = {c.func.id if isinstance(c.func, ast.Name) else c.func.attr for c in ast.walk(_pwri_check_store[0])
                if isinstance(c, ast.Call) and isinstance(c.func, (ast.Name, ast.Attribute))}
check("garmin_personal_writer.py: check_store lists with _list_strict and never with list_days, list_source_days, glob, rglob or iterdir "
      "(a listing error must not read as an empty store, audit P4 run 2, F1)",
      "_list_strict" in _pwri_called and not (_pwri_called & _PWRI_LENIENT))
_pwri_strict = [n for n in _pwri_tree.body if isinstance(n, ast.FunctionDef) and n.name == "_list_strict"]
_pwri_strict_calls = {c.func.attr for c in ast.walk(_pwri_strict[0]) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)} if _pwri_strict else set()
_pwri_strict_exc = [h.type.id for tr in (ast.walk(_pwri_strict[0]) if _pwri_strict else []) if isinstance(tr, ast.Try)
                    for h in tr.handlers if isinstance(h.type, ast.Name)]
check("garmin_personal_writer.py: _list_strict lists with os.listdir (no glob) and catches FileNotFoundError and nothing else",
      len(_pwri_strict) == 1 and "listdir" in _pwri_strict_calls and not (_pwri_strict_calls & {"glob", "rglob", "iterdir"})
      and _pwri_strict_exc == ["FileNotFoundError"])

# ── garmin_import_mirror.py: a name from a container reaches a log line or a message only through _log_name (P4f, audit F2) ──
_imir_path = _ROOT / "garmin" / "garmin_import_mirror.py"
_imir_tree = ast.parse(_imir_path.read_text(encoding="utf-8"))
_IMIR_NAME_VARS = {"rel_path", "counter_rel"}


def _imir_raw_names(tree):
    """Line numbers of f-strings that put a container name in as it is (a name, or an attribute rel_path), not through _log_name."""
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            for part in node.values:
                if isinstance(part, ast.FormattedValue):
                    v = part.value
                    if (isinstance(v, ast.Name) and v.id in _IMIR_NAME_VARS) or (isinstance(v, ast.Attribute) and v.attr == "rel_path"):
                        bad.append(node.lineno)
    return bad


_imir_calls = [n for n in ast.walk(_imir_tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_log_name"]
check("garmin_import_mirror.py: kein f-String setzt rel_path oder counter_rel roh ein, nur über _log_name (P4f, F2)",
      _imir_raw_names(_imir_tree) == [])
check("garmin_import_mirror.py: der Wächter greift nicht ins Leere: _log_name existiert, wird mindestens zwanzigmal aufgerufen und kürzt auf 100 ASCII-Zeichen",
      len(_imir_calls) >= 20 and "ascii(name)[:100]" in _imir_path.read_text(encoding="utf-8")
      and _imir_raw_names(ast.parse('f"x {rel_path}"')) == [1] and _imir_raw_names(ast.parse('f"x {e.rel_path}"')) == [1]
      and _imir_raw_names(ast.parse('f"x {_log_name(rel_path)}"')) == [])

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
_PORCH_ALLOWED = {"garmin_backup_personal", "garmin_bulk_writer", "garmin_config", "garmin_personal_api", "garmin_personal_day",
                  "garmin_personal_finish", "garmin_personal_lock", "garmin_personal_run", "garmin_personal_writer", "garmin_quality",
                  "garmin_sync"}
_PORCH_FORBIDDEN = ("garmin_collector", "garmin_api", "garminconnect", "requests", "keyring", "garmin_security", "garmin_redact",
                    "garmin_personal_key", "garmin_writer", "garmin_source_writer", "garmin_validator", "garmin_normalizer",
                    "garmin_personal_adapter", "atomic_io", "garmin_backup_bulk", "garmin_backup_common")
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
check("garmin_personal_orchestrator.py: Modulebene nur Standardbibliothek und die erlaubten Projektmodule (alle elf genutzt, P6c-2: auch die Sperre)",
      bool(_porch_top_names) and set(_porch_top_names) <= set(sys.stdlib_module_names) | _PORCH_ALLOWED and _PORCH_ALLOWED <= set(_porch_top_names))
check("garmin_personal_orchestrator.py: kein Collector-, garmin_api-, garminconnect-, Netz-, Schlüssel-, Redaktions-, anderes Schreiber-, Normalisierer-, Adapter-, atomic_io- oder Bulk-Backup-Modul importiert",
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

# ── 5j2. garmin_writer.py — day_winners (v1.7.9.6, P5d): die Anzeige des Gewinners liest nur ──
# Die Funktion löst den Tag mit den vorhandenen Funktionen auf und vergleicht das Ergebnis mit den drei Seiten. Sie schreibt nichts,
# loggt nichts, berührt weder atomic_io noch die Konfiguration noch eine Datei und fängt nur die Datumsprüfung ab: ein fehlendes
# Modul oder ein unerwarteter Fehler steigt laut auf (wie bei resolve_preview). Geprüft werden die Aufrufnamen (nur eine feste
# Liste), die gelesenen Namen und die Fangstellen.
_dw_fn = next((n for n in _gw_tree.body if isinstance(n, ast.FunctionDef) and n.name == "day_winners"), None)
check("garmin_writer.py: day_winners existiert (der Wächter greift nicht ins Leere), ein Argument date_str",
      _dw_fn is not None and [a.arg for a in _dw_fn.args.args] == ["date_str"])
_dw_calls = {(n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "?"))
             for n in ast.walk(_dw_fn) if isinstance(n, ast.Call)} if _dw_fn is not None else {"?"}
_dw_names = {n.id for n in ast.walk(_dw_fn) if isinstance(n, ast.Name)} if _dw_fn is not None else {"?"}
_dw_allowed = {"fromisoformat", "dict", "bool", "any", "values", "isinstance", "_usable_aggregates", "_usable_personal",
               "_raw_for_resolve", "normalize", "deepcopy", "_merge_personal", "_resolve", "items", "get", "_is_empty"}
check("garmin_writer.py: day_winners ruft nur die erlaubten Namen (Auflösung, Prüfung, Lesen), keinen Schreib- oder Sicherungsweg",
      _dw_calls <= _dw_allowed and {"_usable_aggregates", "_usable_personal", "_raw_for_resolve", "_merge_personal", "_resolve"} <= _dw_calls)
check("garmin_writer.py: day_winners nennt weder atomic_io (aio) noch die Konfiguration (cfg) noch json, open, log oder die Sicherung",
      not ({"aio", "cfg", "json", "open", "log", "_backup", "_write_summary_file", "write_day", "write_summary_only", "restore_day_files"} & _dw_names))
_dw_tries = [n for n in ast.walk(_dw_fn) if isinstance(n, ast.Try)] if _dw_fn is not None else []
check("garmin_writer.py: day_winners fängt genau eine Stelle ab, die Datumsprüfung (TypeError, ValueError), keinen blanken except",
      len(_dw_tries) == 1 and len(_dw_tries[0].handlers) == 1
      and {getattr(e, "id", "?") for e in _dw_tries[0].handlers[0].type.elts} == {"TypeError", "ValueError"})
check("garmin_writer.py: der Marker def day_winners steht im Manifest",
      "def day_winners" in build_manifest.SCRIPT_SIGNATURES_BASE["garmin/garmin_writer.py"])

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
check("garmin_personal_finish.py: aus garmin_quality nur assess_quality, assess_quality_fields, record_personal_entries, record_personal_days und catch_up_personal_days, kein Lock, kein Laden, kein Speichern",
      _pfin_attrs("quality") == {"assess_quality", "assess_quality_fields", "record_personal_entries", "record_personal_days",
                                   "catch_up_personal_days"})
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

# ═══════════════════════════════════════════════════════════════
#  7c. Schema-Konstanten des Personal-Silos (v1.7.9.5, P4e)
# ═══════════════════════════════════════════════════════════════
# Die Schema-Zahlen des Personal-Silos stehen im Schreiber (PERSONAL_SCHEMA_VERSION, EMPTY_SCHEMA_VERSION); die
# Landkarte (maps/garmin_health_map.py) führt mit _PERSONAL_MAX_SCHEMA eine zweite Zahl, die test_broker.py gegen den
# Schreiber prüft. Jede weitere Zuweisung an einen Namen mit SCHEMA und PERSONAL/EMPTY im Produktivcode ist ein
# Duplikat, das einen eigenen Gleichheitstest braucht: der Test wird rot, bis die Stelle hier eingetragen ist.
section("7c. Personal-Schema-Konstanten (ein Eigentümer, eine geprüfte Kopie)")

_PERSONAL_SCHEMA_OWNERS = {
    "garmin/garmin_personal_writer.py": {"PERSONAL_SCHEMA_VERSION", "EMPTY_SCHEMA_VERSION"},
    "maps/garmin_health_map.py": {"_PERSONAL_MAX_SCHEMA"},   # gleich dem Schreiber: tests/test_broker.py
}


def _personal_schema_names(source):
    """Namen, denen im Quelltext etwas zugewiesen wird (auch in Klassen und Funktionen) und die SCHEMA mit PERSONAL oder EMPTY nennen."""
    names = set()
    for node in ast.walk(ast.parse(source)):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            targets = [node.target]
        for t in targets:
            for leaf in ast.walk(t):
                name = leaf.id if isinstance(leaf, ast.Name) else leaf.attr if isinstance(leaf, ast.Attribute) else ""
                up = name.upper()
                if "SCHEMA" in up and ("PERSONAL" in up or "EMPTY" in up):
                    names.add(name)
    return names


check("7c der Finder erkennt Zuweisung, Annotation, Attribut und Zuweisung in einer Funktion, nicht den bloßen Lesezugriff",
      _personal_schema_names("PERSONAL_SCHEMA_VERSION = 1\nX: int\n_PERSONAL_MAX_SCHEMA: int = 2\n"
                             "def f():\n    EMPTY_SCHEMA_VERSION = 3\nm.PERSONAL_SCHEMA = 4\ny = PERSONAL_SCHEMA_VERSION + 1\n")
      == {"PERSONAL_SCHEMA_VERSION", "_PERSONAL_MAX_SCHEMA", "EMPTY_SCHEMA_VERSION", "PERSONAL_SCHEMA"})
check("7c ... und nicht SCHEMA ohne PERSONAL oder EMPTY (SCHEMA_VERSION des Containers) und nicht PERSONAL ohne SCHEMA",
      _personal_schema_names("SCHEMA_VERSION = 1\nPERSONAL_DIR = 2\nBULK_SCHEMA_VERSION = 3\n") == set())

_p_found = {}
for _p in sorted(_ROOT.rglob("*.py")):
    _rp = _p.relative_to(_ROOT).parts
    if _rp[0] in _ATOMIC_SKIP_TOP or any(part == "__pycache__" or part.startswith(".") for part in _rp):
        continue
    _names = _personal_schema_names(_p.read_text(encoding="utf-8"))
    if _names:
        _p_found["/".join(_rp)] = _names

check("7c die Schema-Konstanten des Personal-Silos stehen genau in den zwei Dateien und unter den Namen der Liste "
      "(ein weiteres Duplikat braucht einen Gleichheitstest und einen Eintrag in _PERSONAL_SCHEMA_OWNERS)",
      _p_found == _PERSONAL_SCHEMA_OWNERS)
if _p_found != _PERSONAL_SCHEMA_OWNERS:
    print(f"    gefunden: {_p_found}")

# -- 7d. erzwungenes Schreiben im Personal-Silo (P5a) -------------------------------------------------------------------
section("7d. Erzwungenes Schreiben im Personal-Silo (P5a): nur die Personal-Force-Refetch-Module nennen die zwei Namen")
_FORCE_NAMES = ("force_write_day", "restore_personal_day_file")
_FORCE_OWNERS = {"garmin/garmin_personal_writer.py", "garmin/garmin_personal_force.py", "garmin/garmin_force_refetch.py"}


def _force_misuse(source):
    """
    Stellen in einem Modul, die den Schutz des Personal-Schreibers umgehen oder umgehen könnten: jede Nennung von force_write_day oder
    restore_personal_day_file (Name, Attribut, Import, Text wie bei getattr, auch ein Alias oder functools.partial), und jeder Aufruf von
    write_day oder import_day_file mit force=, mit ** oder * oder mit einem Argument mehr, als die Schreiber ohne force kennen
    (write_day: 4, import_day_file: 3; das force steht an der letzten Stelle).
    """
    found = []
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in _FORCE_NAMES:
            found.append((node.lineno, node.id))
        elif isinstance(node, ast.Attribute) and node.attr in _FORCE_NAMES:
            found.append((node.lineno, node.attr))
        elif isinstance(node, ast.alias) and node.name in _FORCE_NAMES:
            found.append((getattr(node, "lineno", 0), node.name))
        elif isinstance(node, ast.alias) and node.name in ("write_day", "import_day_file") and node.asname:
            found.append((getattr(node, "lineno", 0), node.name + " under another name"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and any(n in node.value for n in _FORCE_NAMES):
            found.append((node.lineno, "text"))
        elif isinstance(node, ast.Call):
            callee = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else None
            if callee in ("write_day", "import_day_file"):
                limit = 4 if callee == "write_day" else 3
                if (any(k.arg is None or k.arg == "force" for k in node.keywords) or len(node.args) > limit
                        or any(isinstance(a, ast.Starred) for a in node.args)):
                    found.append((node.lineno, callee + " with force"))
    return found


check("7d der Finder erkennt Name, Attribut, Import mit Alias, Text (getattr) und partial",
      all(_force_misuse(_s) for _s in (
          "x.force_write_day(a)\n", "force_write_day(a)\n", "from m import restore_personal_day_file as r\n",
          "getattr(m, 'force_write_day')\n", "import functools\nfunctools.partial(m.restore_personal_day_file, 'raw')\n")))
check("7d ... und jeden Aufruf von write_day oder import_day_file mit force= (Name, Position, ** und *)",
      all(_force_misuse(_s) for _s in (
          "pw.write_day(d, r, raw, force=True)\n", "pw.write_day(d, r, raw, None, True)\n", "pw.write_day(*args)\n",
          "pw.import_day_file('raw', d, data, True)\n", "pw.import_day_file('raw', d, data, force=True)\n", "pw.import_day_file(**kw)\n",
          "write_day(d, r, raw, **kw)\n", "from m import write_day as wd\n", "from m import import_day_file as f\n")))
check("7d ... und lässt die gewöhnlichen Aufrufe und fremde force= in Ruhe",
      not any(_force_misuse(_s) for _s in (
          "pw.write_day(d, r, raw)\n", "pw.write_day(d, r, raw, None)\n", "pw.import_day_file('raw', d, data)\n",
          "garmin_writer.write_day(n, s, d)\n", "_fetch(client, d, force=True)\n", "x = 'write_day'\n",
          "from m import write_day\n", "import garmin_personal_writer as pw\n")))

_force_found, _force_scanned, _force_dirs = {}, 0, set()
for _p in sorted(_ROOT.rglob("*.py")):
    _rp = _p.relative_to(_ROOT).parts
    if _rp[0] in _ATOMIC_SKIP_TOP or any(part == "__pycache__" or part.startswith(".") for part in _rp):
        continue
    if "/".join(_rp) in _FORCE_OWNERS:
        continue
    _force_scanned += 1
    _force_dirs.add(_rp[0])
    _hits = _force_misuse(_p.read_text(encoding="utf-8"))
    if _hits:
        _force_found["/".join(_rp)] = _hits

check("7d die Wächter-Suche hat die Produktivdateien wirklich gelesen (nicht ins Leere), auch app/ und garmin/",
      _force_scanned > 50 and {"app", "garmin"} <= _force_dirs)
check("7d die erlaubten Eigentümer sind genau der Schreiber und die zwei Personal-Force-Refetch-Module (eine Änderung braucht eine Entscheidung)",
      _FORCE_OWNERS == {"garmin/garmin_personal_writer.py", "garmin/garmin_personal_force.py", "garmin/garmin_force_refetch.py"})
check("7d force_write_day, restore_personal_day_file und write_day/import_day_file mit force= kommen in keinem Modul außer dem Personal-Schreiber "
      "und den Personal-Force-Refetch-Modulen vor (ein neuer Aufrufer braucht eine Entscheidung und einen Eintrag in _FORCE_OWNERS)",
      not _force_found)
if _force_found:
    print(f"    gefunden: {_force_found}")
check("7d der Personal-Schreiber selbst nennt beide Namen (der Wächter greift nicht ins Leere)",
      all(n in (_ROOT / "garmin/garmin_personal_writer.py").read_text(encoding="utf-8") for n in _FORCE_NAMES))

# ── 7e. garmin_force_refetch und das Personal-Silo (P5b) ───────────────────────────────────────────────────
# Das Modul darf dem Personal-Schreiber nur zwei Dinge entnehmen: den Pfad eines Tages (day_file_path, lesend) und das
# Zurückspielen (restore_personal_day_file). Es baut nie selbst einen Pfad ins Silo (keine PERSONAL_*-Konstante der
# Konfiguration) und schreibt nie anders als über den Schreiber. Der Schreiber wird nur INNERHALB der zwei Personal-Funktionen
# importiert, damit das alte Paar snapshot_source/restore_snapshot (Build A) nicht an ihm hängt.
_FFR_PATH = _ROOT / "garmin/garmin_force_refetch.py"
_ffr_tree = ast.parse(_FFR_PATH.read_text(encoding="utf-8"))
_ffr_names = ({n.id for n in ast.walk(_ffr_tree) if isinstance(n, ast.Name)}
              | {n.attr for n in ast.walk(_ffr_tree) if isinstance(n, ast.Attribute)})
_ffr_strings = [n.value for n in ast.walk(_ffr_tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
_FFR_SILO_WRITE_NAMES = {"force_write_day", "write_day", "import_day_file", "import_empty_answers", "record_empty_answer",
                         "reset_empty_answer"}
check("7e garmin_force_refetch nimmt dem Personal-Schreiber nur restore_personal_day_file und day_file_path ab: kein write_day, "
      "force_write_day, import_day_file, import_empty_answers, record_ oder reset_empty_answer",
      {"restore_personal_day_file", "day_file_path"} <= _ffr_names and not (_ffr_names & _FFR_SILO_WRITE_NAMES))
check("7e garmin_force_refetch baut nie selbst einen Pfad ins Silo: keine PERSONAL_*-Konstante der Konfiguration, auch nicht als Text",
      not any(n.startswith("PERSONAL_") for n in _ffr_names) and not any("PERSONAL_" in t for t in _ffr_strings))
_ffr_top = sorted(a.name for n in _ffr_tree.body if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names)
check("7e garmin_force_refetch importiert auf Modulebene nur json, logging, os, datetime.date, atomic_io und garmin_config (der Schreiber nur in den Personal-Funktionen)",
      _ffr_top == ["atomic_io", "date", "garmin_config", "json", "logging", "os"])
_ffr_inner = {}
for _fn in ast.walk(_ffr_tree):
    if isinstance(_fn, ast.FunctionDef):
        _ffr_inner[_fn.name] = {a.name for n in ast.walk(_fn) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
check("7e der Personal-Schreiber wird nur in snapshot_personal und restore_personal importiert, in keiner anderen Funktion",
      {k for k, v in _ffr_inner.items() if "garmin_personal_writer" in v} == {"snapshot_personal", "restore_personal"})
# P5c-2a: die Zusammenfassung. Der Pfad entsteht nur in _summary_path (nach der Datumsprüfung), geschrieben wird nur über
# atomic_io (die Kopie) und garmin_writer.restore_day_files (das Zurückspielen, mit summary_bytes); garmin_writer wird nur in
# restore_summary importiert.
_ffr_fn = {n.name: n for n in ast.walk(_ffr_tree) if isinstance(n, ast.FunctionDef)}


def _ffr_fn_names(name):
    fn = _ffr_fn[name]
    return ({n.id for n in ast.walk(fn) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)})


check("7e garmin_writer wird nur in restore_summary importiert",
      {k for k, v in _ffr_inner.items() if "garmin_writer" in v} == {"restore_summary"})
check("7e der Pfad von summary/ entsteht nur in _summary_path: SUMMARY_DIR und SUMMARY_FILE_PREFIX stehen in keiner anderen Funktion",
      {k for k in _ffr_fn if {"SUMMARY_DIR", "SUMMARY_FILE_PREFIX"} & _ffr_fn_names(k)} == {"_summary_path"})
check("7e restore_summary schreibt nur über restore_day_files des Schreibers: kein write_atomic, write_bytes, write_text, open, replace",
      "restore_day_files" in _ffr_fn_names("restore_summary")
      and not ({"write_atomic", "write_bytes", "write_text", "open", "replace", "rename"} & _ffr_fn_names("restore_summary")))
check("7e snapshot_summary schreibt nur über atomic_io (write_atomic) und entfernt nur über _drop_copy: kein write_bytes, write_text, open, unlink, restore_day_files",
      "write_atomic" in _ffr_fn_names("snapshot_summary")
      and not ({"write_bytes", "write_text", "open", "unlink", "restore_day_files", "replace", "rename"} & _ffr_fn_names("snapshot_summary")))
check("7e restore_summary ruft restore_day_files nur mit summary_bytes (nie raw_bytes)",
      all([k.arg for k in c.keywords] == ["summary_bytes"] and len(c.args) == 1
          for c in ast.walk(_ffr_fn["restore_summary"]) if isinstance(c, ast.Call) and getattr(c.func, "attr", "") == "restore_day_files"))
_ffr_markers = build_manifest.SCRIPT_SIGNATURES_BASE["garmin/garmin_force_refetch.py"]
_ffr_src = _FFR_PATH.read_text(encoding="utf-8")
check("7e Manifest: die vier Marker von garmin_force_refetch (Personal und Zusammenfassung) und day_file_path des Schreibers stehen im Manifest und im Code",
      {"def snapshot_personal", "def restore_personal", "def snapshot_summary", "def restore_summary"} <= set(_ffr_markers) and all(m in _ffr_src for m in _ffr_markers)
      and "def day_file_path" in build_manifest.SCRIPT_SIGNATURES_BASE["garmin/garmin_personal_writer.py"]
      and "def day_file_path" in (_ROOT / "garmin/garmin_personal_writer.py").read_text(encoding="utf-8"))

# ── 7f. garmin_personal_force: der Commit schreibt nur über die Alleinschreiber (P5c-2b) ──────────────────────────
# Das Modul hat zwei Teile: die Vorschau (liest nur; ihre Regel prüft test_personal_force) und den Commit. Der Commit ruft nur die
# Alleinschreiber auf (Silo und Zähler: garmin_personal_writer; summary/: garmin_writer; Sicherungen: garmin_force_refetch;
# Qualitätslog: garmin_personal_finish und garmin_quality unter QUALITY_LOCK) und schreibt nie selbst. Jede Funktion des Moduls ist
# einem der zwei Teile zugeordnet (eine neue Funktion braucht eine Entscheidung).
_PF_PATH = _ROOT / "garmin/garmin_personal_force.py"
_pf_src = _PF_PATH.read_text(encoding="utf-8")
_pf_tree = ast.parse(_pf_src)
_pf_fn = {n.name: n for n in _pf_tree.body if isinstance(n, ast.FunctionDef)}
_PF_READ_ONLY = {"preview", "_stop_reason", "_entry", "_newer", "_read_stored", "_label_of", "_preview_day"}
_PF_COMMIT = {"commit", "finish_days", "_commit_day", "_restore", "_log_usable_now", "_check_commit_args", "_is_writable", "_out",
              "_is_iso_day"}


def _pf_names(*fn_names):
    out = set()
    for name in fn_names:
        fn = _pf_fn[name]
        out |= {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}
    return out


def _pf_attrs(*fn_names):
    """{(Alias, Attribut)} aller Zugriffe der Form alias.attr in den Funktionen."""
    out = set()
    for name in fn_names:
        for n in ast.walk(_pf_fn[name]):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
                out.add((n.value.id, n.attr))
    return out


_pf_imports = {}
for _n in _pf_tree.body:
    if isinstance(_n, ast.Import):
        for _a in _n.names:
            _pf_imports[_a.asname or _a.name] = _a.name
    elif isinstance(_n, ast.ImportFrom):
        for _a in _n.names:
            _pf_imports[_a.asname or _a.name] = f"{_n.module}.{_a.name}"
check("7f jede Funktion von garmin_personal_force ist der Vorschau (nur lesen) oder dem Commit zugeordnet",
      set(_pf_fn) == _PF_READ_ONLY | _PF_COMMIT and not (_PF_READ_ONLY & _PF_COMMIT))
check("7f die Modulebenen-Importe: genau die Module der Vorschau und die fünf des Commits (garmin_config, garmin_force_refetch, "
      "garmin_personal_finish, garmin_personal_lock, garmin_writer)",
      _pf_imports == {"copy": "copy", "logging": "logging", "date": "datetime.date", "datetime": "datetime.datetime", "cfg": "garmin_config",
                      "ffr": "garmin_force_refetch", "normalizer": "garmin_normalizer", "adapter": "garmin_personal_adapter",
                      "papi": "garmin_personal_api", "day_mod": "garmin_personal_day", "fin": "garmin_personal_finish",
                      "plock": "garmin_personal_lock", "writer": "garmin_personal_writer", "quality": "garmin_quality", "gw": "garmin_writer"})
_PF_ALLOWED = {
    "writer": {"force_write_day", "reset_empty_answer", "lock_path", "KEPT", "WRITTEN", "UNCHANGED"},
    "plock": {"try_lock"},
    "gw": {"rebuild_summary"},
    "ffr": {"snapshot_personal", "snapshot_summary", "restore_personal", "restore_summary"},
    "fin": {"log_is_usable", "apply_personal"},
    "quality": {"QUALITY_LOCK", "_load_quality_log", "_save_quality_log"},
    "cfg": {"QUALITY_LOG_FILE"},
    "log": {"info", "warning", "error"},
}
_pf_used = _pf_attrs(*_PF_COMMIT)
check("7f der Commit nimmt den Alleinschreibern nur die erlaubten Namen ab (writer: force_write_day, reset_empty_answer, lock_path, KEPT, WRITTEN, UNCHANGED; "
      "plock: try_lock; "
      "gw: rebuild_summary; ffr: die vier Sicherungsfunktionen; fin: log_is_usable, apply_personal; quality: QUALITY_LOCK und das Laden/Speichern)",
      all(attr in _PF_ALLOWED.get(alias, {"fromisoformat"} if alias == "date" else set())
          for alias, attr in _pf_used if alias in _pf_imports or alias == "log")
      and {alias for alias, _a in _pf_used if alias in _pf_imports} <= set(_PF_ALLOWED) | {"date"})
check("7f der Commit ruft nie die API, nie den Normalisierer, nie den Adapter und nie die Tagesschritte der Vorschau",
      not (_pf_names(*_PF_COMMIT) & {"adapter", "normalizer", "papi", "day_mod", "fetch_answers", "fetch_day", "preview", "build_raw",
                                     "assess_quality", "load_day", "load_source", "write_day", "import_day_file",
                                     "restore_personal_day_file", "import_empty_answers", "record_empty_answer", "restore_day_files",
                                     "record_personal_days", "record_personal_entries", "record_attempt"}))
_PF_WRITE_PRIMITIVES = {"write_text", "write_bytes", "write_atomic", "unlink", "mkdir", "rmtree", "open", "replace", "rename", "remove",
                        "copyfile", "copy2", "move", "shutil", "os", "fsync", "touch", "truncate"}
check("7f das ganze Modul schreibt nie selbst: keine Schreib-Grundfunktion (write_text, write_bytes, write_atomic, unlink, mkdir, rmtree, open, replace, rename ...)",
      not (_pf_names(*_pf_fn) & _PF_WRITE_PRIMITIVES))


def _pf_calls(fn_name, callee):
    return [c for c in ast.walk(_pf_fn[fn_name]) if isinstance(c, ast.Call)
            and (getattr(c.func, "attr", None) == callee or getattr(c.func, "id", None) == callee)]


_pf_fw = _pf_calls("_commit_day", "force_write_day")
_pf_ap = _pf_calls("finish_days", "apply_personal")
_pf_rb = _pf_calls("_commit_day", "rebuild_summary")
check("7f force_write_day wird genau einmal und ohne Schlüsselwort aufgerufen (das Erzwingen ist die Eigenschaft des Aufrufers, kein force= im Commit), "
      "rebuild_summary mit einem Tag, apply_personal mit drei Argumenten",
      len(_pf_fw) == 1 and len(_pf_fw[0].args) == 3 and not _pf_fw[0].keywords
      and len(_pf_rb) == 1 and len(_pf_rb[0].args) == 1 and not _pf_rb[0].keywords
      and len(_pf_ap) == 1 and len(_pf_ap[0].args) == 3 and not _pf_ap[0].keywords)
_pf_cd = {n: min((c.lineno for c in _pf_calls("_commit_day", n)), default=0)
          for n in ("snapshot_personal", "snapshot_summary", "force_write_day", "rebuild_summary", "reset_empty_answer")}
check("7f die Reihenfolge eines Tages im Quelltext: Sicherungen, Schreiben, Neubau der Zusammenfassung, erst dann der Zähler",
      all(_pf_cd.values()) and _pf_cd["snapshot_personal"] < _pf_cd["snapshot_summary"] < _pf_cd["force_write_day"]
      < _pf_cd["rebuild_summary"] < _pf_cd["reset_empty_answer"])
check("7f der Weg zurück (restore_personal, restore_summary) steht nur in _restore, der Zähler (reset_empty_answer) nur in _commit_day, "
      "die Sicherungen nur in _commit_day",
      {k for k in _pf_fn if {"restore_personal", "restore_summary"} & _pf_names(k)} == {"_restore"}
      and {k for k in _pf_fn if "reset_empty_answer" in _pf_names(k)} == {"_commit_day"}
      and {k for k in _pf_fn if {"snapshot_personal", "snapshot_summary"} & _pf_names(k)} == {"_commit_day"})


def _pf_with_lock_calls(fn_name):
    """Die Aufrufe von _load_quality_log und _save_quality_log, die in einem 'with quality.QUALITY_LOCK' stehen, und alle Aufrufe davon."""
    inside, total = [], []
    for c in ast.walk(_pf_fn[fn_name]):
        if isinstance(c, ast.Call) and getattr(c.func, "attr", None) in ("_load_quality_log", "_save_quality_log"):
            total.append(c)
    for w in ast.walk(_pf_fn[fn_name]):
        if isinstance(w, ast.With) and any(isinstance(i.context_expr, ast.Attribute) and i.context_expr.attr == "QUALITY_LOCK" for i in w.items):
            inside += [c for b in w.body for c in ast.walk(b) if isinstance(c, ast.Call)
                       and getattr(c.func, "attr", None) in ("_load_quality_log", "_save_quality_log")]
    return len(inside), len(total)


check("7f das Qualitätslog wird nur in _log_usable_now (laden) und finish_days (laden und speichern) angefasst, und jeder dieser Aufrufe steht "
      "in einem 'with quality.QUALITY_LOCK'",
      {k for k in _pf_fn if {"_load_quality_log", "_save_quality_log"} & _pf_names(k)} == {"_log_usable_now", "finish_days"}
      and _pf_with_lock_calls("_log_usable_now") == (1, 1) and _pf_with_lock_calls("finish_days") == (2, 2))
check("7f QUALITY_LOCK wird nur in diesen zwei Funktionen genommen (nicht um die Tage, nicht in commit)",
      {k for k in _pf_fn if "QUALITY_LOCK" in _pf_names(k)} == {"_log_usable_now", "finish_days"})
_pf_markers = build_manifest.SCRIPT_SIGNATURES_BASE["garmin/garmin_personal_force.py"]
check("7f Manifest: die drei Marker von garmin_personal_force stehen im Manifest und im Code",
      {"def preview", "def commit", "def finish_days"} <= set(_pf_markers) and all(m in _pf_src for m in _pf_markers))

# -- 7g. die Sperre gegen zwei Personal-Läufe (P6c-1) ---------------------------------------------------------------------
section("7g. Die Dateisperre (P6c-1, P6c-2, MCP-stdio S1): genau drei Aufrufer, der Personal-Dateiname nur in garmin_config und im Schreiber")
# Die Aufrufer sind der Personal-Lauf und der Commit des Force-Refetch (P6c-2) und, mit eigener Datei, der Cache-Sync
# (clients/mcp_update, MCP-stdio S1); eine Änderung dieser Menge braucht eine Entscheidung.
# Den Ort der Datei kennen nur die Konfiguration (der Name) und der Personal-Schreiber (lock_path baut den Pfad, er besitzt personal/).
_LOCK_USERS = {"garmin/garmin_personal_orchestrator.py", "garmin/garmin_personal_force.py", "clients/mcp_update.py"}
_LOCK_NAME_OWNERS = {"garmin/garmin_config.py", "garmin/garmin_personal_writer.py"}
_LOCK_MODULE = "garmin/garmin_personal_lock.py"


def _lock_uses(source):
    """(importiert das Modul, nennt den Dateinamen oder die Konstante) einer Quelle; AST, auch Alias und Text."""
    tree = ast.parse(source)
    imports = names = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(a.name == "garmin_personal_lock" for a in node.names):
            imports = True
        elif isinstance(node, ast.ImportFrom) and (node.module == "garmin_personal_lock"
                                                    or any(a.name == "garmin_personal_lock" for a in node.names)):
            imports = True
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and "garmin_personal_lock" in node.value:
            imports = True
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and "personal_run.lock" in node.value:
            names = True
        elif isinstance(node, ast.Name) and node.id == "PERSONAL_LOCK_FILE_NAME":
            names = True
        elif isinstance(node, ast.Attribute) and node.attr == "PERSONAL_LOCK_FILE_NAME":
            names = True
        elif isinstance(node, ast.alias) and node.name == "PERSONAL_LOCK_FILE_NAME":
            names = True
    return imports, names


check("7g der Finder erkennt Import, from-Import, Alias, Text (importlib) und den Dateinamen oder die Konstante",
      all(_lock_uses(_s)[0] for _s in ("import garmin_personal_lock\n", "import garmin_personal_lock as pl\n",
                                        "from garmin_personal_lock import try_lock\n", "from garmin import garmin_personal_lock\n",
                                        "importlib.import_module('garmin_personal_lock')\n"))
      and all(_lock_uses(_s)[1] for _s in ("x = 'personal_run.lock'\n", "cfg.PERSONAL_LOCK_FILE_NAME\n",
                                            "from garmin_config import PERSONAL_LOCK_FILE_NAME\n", "PERSONAL_LOCK_FILE_NAME\n"))
      and _lock_uses("import os\nx = 'personal_empty_answers.json'\n") == (False, False))
_lock_importers, _lock_name_files, _lock_scanned = set(), set(), 0
for _p in sorted(_ROOT.rglob("*.py")):
    _rp = _p.relative_to(_ROOT).parts
    if _rp[0] in _ATOMIC_SKIP_TOP or any(part == "__pycache__" or part.startswith(".") for part in _rp):
        continue
    _rel = "/".join(_rp)
    if _rel == _LOCK_MODULE:
        continue
    _lock_scanned += 1
    _imp, _nm = _lock_uses(_p.read_text(encoding="utf-8"))
    if _imp:
        _lock_importers.add(_rel)
    if _nm:
        _lock_name_files.add(_rel)
check("7g die Wächter-Suche hat die Produktivdateien wirklich gelesen (nicht ins Leere)", _lock_scanned > 50)
check("7g die Sperre importieren genau die drei Aufrufer (Personal-Lauf, Commit des Force-Refetch, Cache-Sync), kein anderes Produktivmodul",
      _lock_importers == _LOCK_USERS)
if _lock_importers != _LOCK_USERS:
    print(f"    gefunden: {sorted(_lock_importers)}")
check("7g der Dateiname und die Konstante stehen in der Produktion nur in garmin_config.py und im Personal-Schreiber "
      "(lock_path baut den Pfad; die Aufrufer und die Sperre kennen ihn nicht)",
      _lock_name_files == _LOCK_NAME_OWNERS)
if _lock_name_files != _LOCK_NAME_OWNERS:
    print(f"    gefunden: {sorted(_lock_name_files)}")
check("7g das Sperr-Modul liest garmin_config nicht und nennt den Dateinamen nicht (der Pfad kommt vom Aufrufer)",
      _lock_uses((_ROOT / _LOCK_MODULE).read_text(encoding="utf-8"))[1] is False
      and not any(isinstance(n, (ast.Import, ast.ImportFrom)) and "garmin_config" in ast.dump(n)
                  for n in ast.walk(ast.parse((_ROOT / _LOCK_MODULE).read_text(encoding="utf-8")))))


def _lock_taking_src(source, fn_name):
    """(die Funktionen, die try_lock rufen, ist der Aufruf in fn_name genau einer mit writer.lock_path() als Argument,
    wird in einem finally von fn_name release() gerufen)."""
    tree = ast.parse(source)
    fns = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}

    def _try_lock_calls(fn):
        return [c for c in ast.walk(fn) if isinstance(c, ast.Call) and getattr(c.func, "attr", None) == "try_lock"]

    takers = sorted(name for name, fn in fns.items() if _try_lock_calls(fn))
    calls = _try_lock_calls(fns[fn_name])
    path_ok = (len(calls) == 1 and len(calls[0].args) == 1 and isinstance(calls[0].args[0], ast.Call)
               and getattr(calls[0].args[0].func, "attr", None) == "lock_path")
    released = any(isinstance(n, ast.Try) and any(isinstance(c, ast.Call) and getattr(c.func, "attr", None) == "release"
                                                  for s in n.finalbody for c in ast.walk(s)) for n in ast.walk(fns[fn_name]))
    return takers, path_ok, released


_LK_GOOD = "def f():\n    k = plock.try_lock(writer.lock_path())\n    try:\n        pass\n    finally:\n        k.release()\n"
check("7g der Finder der Aufrufe erkennt eine saubere Sperre, eine ohne finally, einen Pfad aus anderer Quelle und eine zweite Stelle",
      _lock_taking_src(_LK_GOOD, "f") == (["f"], True, True)
      and _lock_taking_src(_LK_GOOD.replace("finally:", "except OSError:"), "f") == (["f"], True, False)
      and _lock_taking_src(_LK_GOOD.replace("writer.lock_path()", "some_path"), "f") == (["f"], False, True)
      and _lock_taking_src(_LK_GOOD + "def g():\n    plock.try_lock(writer.lock_path())\n", "f")[0] == ["f", "g"])
_lk_orch = _lock_taking_src((_ROOT / "garmin/garmin_personal_orchestrator.py").read_text(encoding="utf-8"), "run_personal")
_lk_force = _lock_taking_src((_ROOT / "garmin/garmin_personal_force.py").read_text(encoding="utf-8"), "commit")
check("7g die Sperre nimmt im Personal-Lauf nur run_personal und im Force-Refetch nur commit (nie die Vorschau, nie finish_days)",
      _lk_orch[0] == ["run_personal"] and _lk_force[0] == ["commit"])
check("7g beide nehmen sie genau einmal, mit dem Pfad aus dem Personal-Schreiber (writer.lock_path()), und geben sie in einem finally frei",
      _lk_orch[1:] == (True, True) and _lk_force[1:] == (True, True))
_lock_markers = build_manifest.SCRIPT_SIGNATURES_BASE["garmin/garmin_personal_lock.py"]
check("7g Manifest: die zwei Marker der Sperre stehen im Manifest und im Code",
      {"def try_lock", "class PersonalLock"} <= set(_lock_markers) and all(m in (_ROOT / _LOCK_MODULE).read_text(encoding="utf-8") for m in _lock_markers))


# -- 7h. Statusmodell der Key-Maske (P6d-1): liest nur, kein Qt, kein Log, nichts aus den Einstellungen ------------------
section("7h. app/key_status.py: das Statusmodell der Key-Maske liest nur (ein Lesevorgang, kein Schreiben, kein Log, kein Qt, keine Einstellungen)")
# Es nimmt aus dem Schlüsselmodul nur key_info und EXPIRY_WARNING_DAYS (Namen, Attribute und Importe, nicht Zeichenketten);
# Docstrings sind von der Zeichenketten-Prüfung ausgenommen. Die Maske (P6d-2) wird dann der einzige Aufrufer.
_KS_REL = "app/key_status.py"
_ks_tree = ast.parse((_ROOT / _KS_REL).read_text(encoding="utf-8"))
_KS_FORBIDDEN = {"store_key", "clear_key", "load_key", "has_key", "get_key_status", "get_expiry", "logging", "log", "logger", "print",
                 "open", "write_text", "write_bytes", "write_atomic", "os", "sys", "environ", "settings", "keyring", "getattr",
                 "setattr", "eval", "exec", "__import__", "importlib", "PyQt6", "QWidget"}


def _ks_imports(tree):
    """Alle importierten Modulnamen eines Baums (auch aus Funktionen heraus)."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            found.append(node.module)
    return found


_ks_top = []
for _n in _ks_tree.body:
    if isinstance(_n, ast.Import):
        _ks_top += [a.name for a in _n.names]
    elif isinstance(_n, ast.ImportFrom):
        _ks_top.append(_n.module)
check("7h key_status.py importiert auf Modulebene nur re und datetime", sorted(_ks_top) == ["datetime", "re"])
check("7h insgesamt kommt dazu genau ein Import: garmin_personal_key, nur in describe() (lazy)",
      sorted(_ks_imports(_ks_tree)) == ["datetime", "garmin_personal_key", "re"]
      and [_f.name for _f in ast.walk(_ks_tree) if isinstance(_f, ast.FunctionDef)
           and any(isinstance(_i, ast.Import) and any(a.name == "garmin_personal_key" for a in _i.names) for _i in ast.walk(_f))] == ["describe"])
_ks_pk_attrs = {_n.attr for _n in ast.walk(_ks_tree)
                if isinstance(_n, ast.Attribute) and isinstance(_n.value, ast.Name) and _n.value.id == "pk"}
check("7h vom Schlüsselmodul werden nur key_info (ein Lesevorgang) und EXPIRY_WARNING_DAYS benutzt: " + ", ".join(sorted(_ks_pk_attrs)),
      _ks_pk_attrs == {"key_info", "EXPIRY_WARNING_DAYS"})
_ks_pk_bases = {id(_n.value) for _n in ast.walk(_ks_tree) if isinstance(_n, ast.Attribute)}
_ks_pk_loose = [_n.lineno for _n in ast.walk(_ks_tree) if isinstance(_n, ast.Name) and _n.id == "pk" and id(_n) not in _ks_pk_bases]
check("7h das Schlüsselmodul (pk) wird nur über pk.<Name> angesprochen: kein Alias, keine Weitergabe, kein vars(pk) (lose Stellen: "
      + ", ".join(str(_l) for _l in _ks_pk_loose) + ")", not _ks_pk_loose)
_ks_names = ({_n.id for _n in ast.walk(_ks_tree) if isinstance(_n, ast.Name)}
             | {_n.attr for _n in ast.walk(_ks_tree) if isinstance(_n, ast.Attribute)}
             | {_a.arg for _a in ast.walk(_ks_tree) if isinstance(_a, ast.arg)})
check("7h key_status.py nennt kein Schreiben des Schlüssels, keinen zweiten Lesepfad, keinen Log, kein print, kein open, keine "
      "Einstellungen, keinen Schlüsselbund und kein Qt: " + ", ".join(sorted(_ks_names & _KS_FORBIDDEN)),
      not (_ks_names & _KS_FORBIDDEN))
_ks_docs = set()
for _n in ast.walk(_ks_tree):
    if isinstance(_n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and _n.body and isinstance(_n.body[0], ast.Expr) \
            and isinstance(_n.body[0].value, ast.Constant) and isinstance(_n.body[0].value.value, str):
        _ks_docs.add(id(_n.body[0].value))
_ks_strings = [_n.value for _n in ast.walk(_ks_tree)
               if isinstance(_n, ast.Constant) and isinstance(_n.value, str) and id(_n) not in _ks_docs]
check("7h keine Zeichenkette (ohne Docstrings) nennt Einstellungen, Schlüsselbund, Qt oder einen Pfad",
      not any(_w in _s.lower() for _s in _ks_strings for _w in ("settings", "keyring", "credential", "pyqt", ".json", "/", "\\")))


def _ks_importer(source):
    """Importiert diese Quelle das Statusmodell (import, from-Import, Alias, Text für importlib)?"""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import) and any(a.name in ("key_status", "app.key_status") for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and (node.module in ("key_status", "app.key_status")
                                                 or any(a.name == "key_status" for a in node.names)):
            return True
        if isinstance(node, ast.Constant) and node.value in ("key_status", "app.key_status"):
            return True
    return False


check("7h der Finder erkennt Import, from-Import, Alias, Text (importlib) und lässt fremde Namen in Ruhe",
      all(_ks_importer(_s) for _s in ("import app.key_status\n", "from app import key_status\n", "from . import key_status as ks\n",
                                       "from app.key_status import describe\n", "importlib.import_module('app.key_status')\n"))
      and not _ks_importer("x = get_enc_key_status()\nself._mcp_cloud_key_status = 1\ny = 'app/key_status.py'\n"))
_ks_users, _ks_scanned = [], 0
for _p in sorted(_ROOT.rglob("*.py")):
    _rp = _p.relative_to(_ROOT).parts
    if _rp[0] in _ATOMIC_SKIP_TOP or any(part == "__pycache__" or part.startswith(".") for part in _rp):
        continue
    if "/".join(_rp) == _KS_REL:
        continue
    _ks_scanned += 1
    if _ks_importer(_p.read_text(encoding="utf-8")):
        _ks_users.append("/".join(_rp))
check("7h die Wächter-Suche hat die Produktivdateien wirklich gelesen (nicht ins Leere)", _ks_scanned > 50)
check("7h genau ein Programmteil importiert key_status: die Maske app/key_mask.py (ihre Anbindung im Einstellungs-Panel kommt mit P6d-2b): "
      + ", ".join(_ks_users), _ks_users == ["app/key_mask.py"])
check("7h Manifest: die zwei Marker von key_status stehen im Manifest und im Code",
      {"def describe", "def expiry_from_choice"} <= set(build_manifest.SCRIPT_SIGNATURES_BASE.get(_KS_REL, []))
      and all(m in (_ROOT / _KS_REL).read_text(encoding="utf-8") for m in ("def describe", "def expiry_from_choice")))


# -- 7k. Die Key-Maske (P6d-2a): nimmt den Schlüssel entgegen, kennt aber kein Schlüsselmodul, keine API, keine Konfiguration ------
section("7k. app/key_mask.py: die Maske bekommt alle Aktionen übergeben (kein Schlüsselmodul, keine API, keine Konfiguration), kein Log, keine Datei")
# store_key, clear_key, test_connection, apply_base_dir ... sind Parameter, keine Importe. Das Blatt darf nur Qt-Widgets, threading und
# das Statusmodell laden; der Schlüssel wird an genau einer Stelle gelesen (_on_save) und das Feld steht im Passwortmodus.
_KM_REL = "app/key_mask.py"
_km_src = (_ROOT / _KM_REL).read_text(encoding="utf-8")
_km_tree = ast.parse(_km_src)
_KM_FORBIDDEN = {"garmin_personal_key", "garmin_personal_api", "garmin_config", "archive_env", "garmin_redact", "keyring", "logging", "log",
                 "logger", "print", "open", "write_text", "write_bytes", "write_atomic", "os", "sys", "environ", "settings", "QSettings",
                 "QClipboard", "clipboard", "getattr", "setattr", "eval", "exec", "__import__", "importlib", "load_key", "has_key",
                 "get_key_status", "get_expiry", "key_info", "pathlib", "Path", "QApplication", "subprocess"}


def _km_imports(tree):
    """Alle importierten Namen eines Baums (auch aus Funktionen heraus); relative from-Importe als '.:name'."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                found += ["." * node.level + (node.module or "") + ":" + a.name for a in node.names]
            else:
                found.append(node.module)
    return found


_km_imp = _km_imports(_km_tree)
check("7k key_mask.py importiert nur threading, PyQt6.QtCore, PyQt6.QtWidgets und key_status (relativ): " + ", ".join(sorted(_km_imp)),
      sorted(_km_imp) == [".:key_status", "PyQt6.QtCore", "PyQt6.QtWidgets", "threading"])
check("7k alle Importe stehen auf Modulebene (kein Import in einer Funktion)",
      len(_km_imp) == sum(len(_n.names) if isinstance(_n, ast.ImportFrom) and _n.level else 1
                          for _n in _km_tree.body if isinstance(_n, (ast.Import, ast.ImportFrom))))
_km_names = ({_n.id for _n in ast.walk(_km_tree) if isinstance(_n, ast.Name)}
             | {_n.attr for _n in ast.walk(_km_tree) if isinstance(_n, ast.Attribute)}
             | {_a.arg for _a in ast.walk(_km_tree) if isinstance(_a, ast.arg)})
check("7k key_mask.py nennt kein Schlüsselmodul, keine API, keine Konfiguration, keinen Schlüsselbund, keinen Log, kein print, kein open, "
      "keine Einstellungen, keine Zwischenablage, keinen Pfad: " + ", ".join(sorted(_km_names & _KM_FORBIDDEN)),
      not (_km_names & _KM_FORBIDDEN))
_km_ks_attrs = {_n.attr for _n in ast.walk(_km_tree)
                if isinstance(_n, ast.Attribute) and isinstance(_n.value, ast.Name) and _n.value.id == "key_status"}
check("7k vom Statusmodell werden nur describe, expiry_from_choice und RUNTIME_CHOICES benutzt: " + ", ".join(sorted(_km_ks_attrs)),
      _km_ks_attrs == {"describe", "expiry_from_choice", "RUNTIME_CHOICES"})
_km_bases = {id(_n.value) for _n in ast.walk(_km_tree) if isinstance(_n, ast.Attribute)}
_km_loose = [_n.lineno for _n in ast.walk(_km_tree) if isinstance(_n, ast.Name) and _n.id == "key_status" and id(_n) not in _km_bases]
check("7k key_status wird nur über key_status.<Name> angesprochen: kein Alias, keine Weitergabe (lose Stellen: "
      + ", ".join(str(_l) for _l in _km_loose) + ")", not _km_loose)
check("7k das Schlüsselfeld steht im Passwortmodus (Qt behält dort nach clear() keinen Rückgängig-Stapel)",
      any(isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute) and _n.func.attr == "setEchoMode"
          and _n.args and isinstance(_n.args[0], ast.Attribute) and _n.args[0].attr == "Password" for _n in ast.walk(_km_tree)))
check("7k der Schlüssel wird an genau einer Stelle gelesen (self._key.text() in _on_save)", _km_src.count("self._key.text()") == 1
      and "self._key.text()" in _km_src.split("def _on_save")[1].split("def _on_remove")[0])
_km_save = next((_n for _n in ast.walk(_km_tree) if isinstance(_n, ast.FunctionDef) and _n.name == "_on_save"), None)
_km_read = [_n.lineno for _n in ast.walk(_km_save) if isinstance(_n, ast.Assign)
            and any(isinstance(_t, ast.Name) and _t.id == "key" for _t in _n.targets)
            and isinstance(_n.value, ast.Call) and isinstance(_n.value.func, ast.Attribute) and _n.value.func.attr == "text"]
_km_clear = [_n.lineno for _n in ast.walk(_km_save) if isinstance(_n, ast.Call)
             and isinstance(_n.func, ast.Attribute) and _n.func.attr == "clear"]
_km_store_all = [_n for _n in ast.walk(_km_tree) if isinstance(_n, ast.Call)
                 and isinstance(_n.func, ast.Attribute) and _n.func.attr == "_store_key"]
_km_store = [_n.lineno for _n in _km_store_all if _n.args and isinstance(_n.args[0], ast.Name) and _n.args[0].id == "key"]
check("7k _on_save: erst lesen (key = ...text()), dann das Feld leeren, dann store_key rufen; store_key wird im ganzen Blatt nur dort gerufen",
      len(_km_read) == len(_km_clear) == len(_km_store) == len(_km_store_all) == 1 and _km_read[0] < _km_clear[0] < _km_store[0])
check("7k die lokale Variable key wird nur in key.strip() und als Argument von store_key gelesen",
      len([_n for _n in ast.walk(_km_save) if isinstance(_n, ast.Name) and _n.id == "key" and isinstance(_n.ctx, ast.Load)]) == 2)
_km_docs = set()
for _n in ast.walk(_km_tree):
    if isinstance(_n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and _n.body and isinstance(_n.body[0], ast.Expr) \
            and isinstance(_n.body[0].value, ast.Constant) and isinstance(_n.body[0].value.value, str):
        _km_docs.add(id(_n.body[0].value))
_km_strings = [_n.value for _n in ast.walk(_km_tree)
               if isinstance(_n, ast.Constant) and isinstance(_n.value, str) and id(_n) not in _km_docs]
# the only two exceptions, by exact value: the web address of Garmin's key page and the HTML frame of that link
_KM_LINK_STRINGS = ("https://connect.garmin.com/app/settings/personalApiToken", '<a href="{url}"{style}>{text}</a>')
check("7k keine Zeichenkette (ohne Docstrings) nennt Einstellungen, Schlüsselbund, Konfiguration oder einen Pfad",
      not any(_w in _s.lower() for _s in _km_strings if _s not in _KM_LINK_STRINGS
              for _w in ("settings", "keyring", "credential", ".json", "/", "\\", "garmin_config")))


def _km_importer(source):
    """Importiert diese Quelle die Maske (import, from-Import, Alias, Text für importlib)?"""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import) and any(a.name in ("key_mask", "app.key_mask") for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and (node.module in ("key_mask", "app.key_mask")
                                                 or any(a.name == "key_mask" for a in node.names)):
            return True
        if isinstance(node, ast.Constant) and node.value in ("key_mask", "app.key_mask"):
            return True
    return False


check("7k der Finder erkennt Import, from-Import, Alias, Text (importlib) und lässt fremde Namen in Ruhe",
      all(_km_importer(_s) for _s in ("import app.key_mask\n", "from app import key_mask\n", "from . import key_mask as km\n",
                                       "from app.key_mask import KeyMask\n", "importlib.import_module('app.key_mask')\n"))
      and not _km_importer("x = get_a_key_mask()\nself._key_mask_btn = 1\ny = 'app/key_mask.py'\n"))
_km_users, _km_scanned = [], 0
for _p in sorted(_ROOT.rglob("*.py")):
    _rp = _p.relative_to(_ROOT).parts
    if _rp[0] in _ATOMIC_SKIP_TOP or any(part == "__pycache__" or part.startswith(".") for part in _rp):
        continue
    if "/".join(_rp) == _KM_REL:
        continue
    _km_scanned += 1
    if _km_importer(_p.read_text(encoding="utf-8")):
        _km_users.append("/".join(_rp))
check("7k die Wächter-Suche hat die Produktivdateien wirklich gelesen (nicht ins Leere)", _km_scanned > 50)
check("7k genau ein Programmteil importiert key_mask: das Anbindungsblatt app/key_mask_wiring.py (7l): "
      + ", ".join(_km_users), _km_users == ["app/key_mask_wiring.py"])
check("7k Manifest: der Marker von key_mask steht im Manifest und im Code",
      "class KeyMask" in build_manifest.SCRIPT_SIGNATURES_BASE.get(_KM_REL, []) and "class KeyMask" in _km_src
      and _KM_REL in build_manifest.SHARED_SCRIPTS)
check("7k die Tests der Maske laufen im Runner (run_tests.ps1)", "tests/test_key_mask.py" in (_ROOT / "run_tests.ps1").read_text(encoding="utf-8"))


# -- 7l. Die Anbindung der Key-Maske (P6d-2b): das einzige Blatt, das die Maske an den echten Schlüsselspeicher legt ----------------
section("7l. app/key_mask_wiring.py und panel_settings.py: Schlüsselmodul und API nur lazy im Anbindungsblatt, das Panel lädt es nur in Variante B")
# Das Anbindungsblatt reicht store_key, clear_key und test_connection nur weiter (nie aufgerufen) und schreibt kein eigenes Log; das Panel
# importiert das Blatt nur in der Methode für Variante B und kennt weder Maske noch Statusmodell noch Schlüsselmodul noch API.
_KW_REL = "app/key_mask_wiring.py"
_PS_REL = "app/panel_settings.py"
_kw_src = (_ROOT / _KW_REL).read_text(encoding="utf-8")
_kw_tree = ast.parse(_kw_src)
_ps_tree = ast.parse((_ROOT / _PS_REL).read_text(encoding="utf-8"))
_KW_FORBIDDEN = {"logging", "log", "logger", "print", "open", "write_text", "write_bytes", "write_atomic", "os", "sys", "environ",
                 "keyring", "QSettings", "getattr", "setattr", "eval", "exec", "__import__", "importlib", "load_key", "has_key",
                 "get_key_status", "get_expiry", "key_info", "garmin_config", "garmin_redact", "pathlib", "Path", "subprocess"}


def _kw_funcs_importing(tree, name):
    """Namen der Funktionen, in denen `name` importiert wird (Modulebene: '<module>')."""
    owners = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for inner in ast.walk(node):
                if isinstance(inner, ast.Import) and any(a.name == name for a in inner.names):
                    owners.append(node.name)
    top = [n for n in tree.body if isinstance(n, ast.Import) and any(a.name == name for a in n.names)]
    return sorted(set(owners)) + (["<module>"] if top else [])


_kw_top = []
for _n in _kw_tree.body:
    if isinstance(_n, ast.Import):
        _kw_top += [a.name for a in _n.names]
    elif isinstance(_n, ast.ImportFrom):
        _kw_top += ["." * _n.level + (_n.module or "") + ":" + a.name for a in _n.names] if _n.level else [_n.module]
check("7l key_mask_wiring.py lädt auf Modulebene nur PyQt6.QtWidgets, archive_env und key_mask: " + ", ".join(sorted(_kw_top)),
      sorted(_kw_top) == [".:archive_env", ".key_mask:KeyMask", "PyQt6.QtWidgets"])
check("7l garmin_personal_key und garmin_personal_api werden nur innerhalb von make_key_mask importiert",
      _kw_funcs_importing(_kw_tree, "garmin_personal_key") == ["make_key_mask"]
      and _kw_funcs_importing(_kw_tree, "garmin_personal_api") == ["make_key_mask"])
_kw_names = ({_n.id for _n in ast.walk(_kw_tree) if isinstance(_n, ast.Name)}
             | {_n.attr for _n in ast.walk(_kw_tree) if isinstance(_n, ast.Attribute)}
             | {_a.arg for _a in ast.walk(_kw_tree) if isinstance(_a, ast.arg)})
check("7l key_mask_wiring.py nennt keinen Log, kein print, kein open, keine Umgebung, keinen Schlüsselbund, keinen zweiten Lesepfad: "
      + ", ".join(sorted(_kw_names & _KW_FORBIDDEN)), not (_kw_names & _KW_FORBIDDEN))
_kw_calls = {_n.func.attr for _n in ast.walk(_kw_tree) if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute)}
check("7l store_key und clear_key werden im Anbindungsblatt nie aufgerufen, nur übergeben: " + ", ".join(sorted(_kw_calls)),
      not ({"store_key", "clear_key", "load_key"} & _kw_calls))
_kw_pk = {_n.attr for _n in ast.walk(_kw_tree) if isinstance(_n, ast.Attribute) and isinstance(_n.value, ast.Name) and _n.value.id == "pk"}
_kw_pa = {_n.attr for _n in ast.walk(_kw_tree) if isinstance(_n, ast.Attribute) and isinstance(_n.value, ast.Name) and _n.value.id == "pa"}
check("7l vom Schlüsselmodul werden nur store_key und clear_key benutzt, von der API nur test_connection: "
      + ", ".join(sorted(_kw_pk | _kw_pa)), _kw_pk == {"store_key", "clear_key"} and _kw_pa == {"test_connection"})
_kw_bases = {id(_n.value) for _n in ast.walk(_kw_tree) if isinstance(_n, ast.Attribute)}
_kw_loose = [_n.lineno for _n in ast.walk(_kw_tree) if isinstance(_n, ast.Name) and _n.id in ("pk", "pa") and id(_n) not in _kw_bases]
check("7l pk und pa werden nur über pk.<Name> und pa.<Name> angesprochen (lose Stellen: " + ", ".join(str(_l) for _l in _kw_loose) + ")",
      not _kw_loose)
_kw_docs = set()
for _n in ast.walk(_kw_tree):
    if isinstance(_n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and _n.body and isinstance(_n.body[0], ast.Expr) \
            and isinstance(_n.body[0].value, ast.Constant) and isinstance(_n.body[0].value.value, str):
        _kw_docs.add(id(_n.body[0].value))
_kw_strings = [_n.value for _n in ast.walk(_kw_tree)
               if isinstance(_n, ast.Constant) and isinstance(_n.value, str) and id(_n) not in _kw_docs]
check("7l keine Zeichenkette im Anbindungsblatt (ohne Docstrings) nennt Schlüsselbund, Konfiguration oder einen Pfad",
      not any(_w in _s.lower() for _s in _kw_strings for _w in ("keyring", "credential", ".json", "/", "\\", "garmin_config")))
_ps_top = []
for _n in _ps_tree.body:
    if isinstance(_n, ast.Import):
        _ps_top += [a.name for a in _n.names]
    elif isinstance(_n, ast.ImportFrom):
        _ps_top += ["." * _n.level + (_n.module or "") + ":" + a.name for a in _n.names] if _n.level else [_n.module]
check("7l panel_settings.py lädt auf Modulebene weder Anbindung noch Maske noch Statusmodell noch Schlüsselmodul noch API: " + ", ".join(_ps_top),
      not any(_x in _t for _t in _ps_top for _x in ("key_mask", "key_status", "garmin_personal", "archive_env")))
_ps_imports_wiring = [_n for _n in ast.walk(_ps_tree) if isinstance(_n, ast.ImportFrom) and _n.level == 1 and _n.module is None
                      and any(a.name == "key_mask_wiring" for a in _n.names)]
_ps_owner = [_f.name for _f in ast.walk(_ps_tree) if isinstance(_f, ast.FunctionDef)
             and any(_i in ast.walk(_f) for _i in _ps_imports_wiring)]
check("7l panel_settings.py importiert key_mask_wiring genau einmal und nur in _build_key_mask (Variante B): " + ", ".join(_ps_owner),
      len(_ps_imports_wiring) == 1 and _ps_owner == ["_build_key_mask"])
_ps_names = ({_n.id for _n in ast.walk(_ps_tree) if isinstance(_n, ast.Name)} | {_n.attr for _n in ast.walk(_ps_tree) if isinstance(_n, ast.Attribute)})
check("7l panel_settings.py nennt weder store_key noch clear_key noch key_info noch describe noch test_connection: "
      + ", ".join(sorted(_ps_names & {"store_key", "clear_key", "key_info", "describe", "test_connection"})),
      not (_ps_names & {"store_key", "clear_key", "key_info", "describe", "test_connection"}))


def _kw_importer(source):
    """Importiert diese Quelle das Anbindungsblatt (import, from-Import, Alias, Text für importlib)?"""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import) and any(a.name in ("key_mask_wiring", "app.key_mask_wiring") for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and (node.module in ("key_mask_wiring", "app.key_mask_wiring")
                                                 or any(a.name == "key_mask_wiring" for a in node.names)):
            return True
        if isinstance(node, ast.Constant) and node.value in ("key_mask_wiring", "app.key_mask_wiring"):
            return True
    return False


check("7l der Finder erkennt Import, from-Import, Alias, Text (importlib) und lässt fremde Namen in Ruhe",
      all(_kw_importer(_s) for _s in ("import app.key_mask_wiring\n", "from app import key_mask_wiring\n", "from . import key_mask_wiring as w\n",
                                       "from app.key_mask_wiring import make_key_mask\n", "importlib.import_module('app.key_mask_wiring')\n"))
      and not _kw_importer("x = get_key_mask_wiring()\ny = 'app/key_mask_wiring.py'\n"))
_kw_users, _kw_scanned = [], 0
for _p in sorted(_ROOT.rglob("*.py")):
    _rp = _p.relative_to(_ROOT).parts
    if _rp[0] in _ATOMIC_SKIP_TOP or any(part == "__pycache__" or part.startswith(".") for part in _rp):
        continue
    if "/".join(_rp) == _KW_REL:
        continue
    _kw_scanned += 1
    if _kw_importer(_p.read_text(encoding="utf-8")):
        _kw_users.append("/".join(_rp))
check("7l die Wächter-Suche hat die Produktivdateien wirklich gelesen (nicht ins Leere)", _kw_scanned > 50)
check("7l genau ein Programmteil importiert key_mask_wiring: panel_settings.py: " + ", ".join(_kw_users), _kw_users == [_PS_REL])
check("7l Manifest: der Marker des Anbindungsblatts steht im Manifest und im Code, die Tests laufen im Runner",
      "def make_key_mask" in build_manifest.SCRIPT_SIGNATURES_BASE.get(_KW_REL, []) and "def make_key_mask" in _kw_src
      and _KW_REL in build_manifest.SHARED_SCRIPTS
      and "tests/test_key_mask_wiring.py" in (_ROOT / "run_tests.ps1").read_text(encoding="utf-8"))


# -- 7m. Der Einstieg des Personal-Laufs (P6e-1) und das Sitzungs-Log-Blatt: kein Schlüsselweg, der Exit-Code kommt nur aus dem Ergebnis ----
section("7m. garmin_personal_entry.py und garmin_session_log.py: erlaubte Importe, kein Schlüsselweg, ein Sitzungs-Log, Exit-Code nur aus dem Ergebnis")
# Der Einstieg ruft run_personal, schreibt das Sitzungs-Log und beendet mit dem Exit-Code des Laufs; er liest weder Schlüssel noch Schlüsselbund
# und lädt nichts von Build A. Das Blatt kennt keine Einstellung. Seit P6e-2 ruft genau der B-Weg in app/outputs/sync.py den Einstieg auf (7n);
# daily_update ruft ihn seit P6e-3b auf (7o).
_PE_REL = "garmin/garmin_personal_entry.py"
_SL_REL = "garmin/garmin_session_log.py"
_pe_src = (_ROOT / _PE_REL).read_text(encoding="utf-8")
_sl_src = (_ROOT / _SL_REL).read_text(encoding="utf-8")
_pe_tree = ast.parse(_pe_src)
_sl_tree = ast.parse(_sl_src)
_M_FORBIDDEN = {"print", "open", "os", "environ", "keyring", "garmin_personal_key", "garmin_personal_api", "garmin_api", "garmin_collector",
                "garminconnect", "get_key", "load_key", "store_key", "clear_key", "key_info", "subprocess", "shutil", "input", "getpass",
                "setattr", "eval", "exec", "__import__", "importlib"}
_SL_FORBIDDEN = {"print", "os", "sys", "environ", "keyring", "garmin_config", "cfg", "subprocess", "getattr", "setattr", "eval", "exec",
                 "__import__", "importlib", "garmin_personal_orchestrator", "garmin_personal_key"}


def _m_top_imports(tree):
    names = []
    for _n in tree.body:
        if isinstance(_n, ast.Import):
            names += [a.name for a in _n.names]
        elif isinstance(_n, ast.ImportFrom):
            names.append(_n.module)
    return sorted(names)


def _m_names(tree):
    return ({_n.id for _n in ast.walk(tree) if isinstance(_n, ast.Name)} | {_n.attr for _n in ast.walk(tree) if isinstance(_n, ast.Attribute)}
            | {_a.arg for _a in ast.walk(tree) if isinstance(_a, ast.arg)})


_pe_top = _m_top_imports(_pe_tree)
check("7m garmin_personal_entry.py lädt auf Modulebene nur logging, sys, garmin_config, Orchestrator, garmin_redact und das Sitzungs-Log-Blatt: "
      + ", ".join(_pe_top), _pe_top == ["garmin_config", "garmin_personal_orchestrator", "garmin_redact", "garmin_session_log", "logging", "sys"])
_pe_names = _m_names(_pe_tree)
check("7m der Einstieg nennt kein print, kein open, keine Umgebung, keinen Schlüsselbund, kein Schlüsselmodul, nichts von Build A: "
      + ", ".join(sorted(_pe_names & _M_FORBIDDEN)), not (_pe_names & _M_FORBIDDEN))
_pe_exits = {ast.unparse(_n.args[0]) for _n in ast.walk(_pe_tree) if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute)
             and _n.func.attr == "exit" and isinstance(_n.func.value, ast.Name) and _n.func.value.id == "sys" and _n.args}
check("7m sys.exit bekommt nur 1 (kein Sitzungs-Log) oder den Exit-Code des Ergebnisses: " + ", ".join(sorted(_pe_exits)),
      _pe_exits == {"1", "exit_code"})
_pe_run = [_n for _n in ast.walk(_pe_tree) if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute) and _n.func.attr == "run_personal"]
check("7m der Einstieg ruft run_personal genau einmal", len(_pe_run) == 1)
_pe_main = next(_n for _n in _pe_tree.body if isinstance(_n, ast.FunctionDef) and _n.name == "main")
_pe_rets = [_n for _n in ast.walk(_pe_main) if isinstance(_n, ast.Return)]
check("7m main() hat genau ein return, ein Wörterbuch aus bool(...) für had_errors und had_incomplete und sonst nichts",
      len(_pe_rets) == 1 and isinstance(_pe_rets[0].value, ast.Dict)
      and [ast.unparse(_k) for _k in _pe_rets[0].value.keys] == ["'had_errors'", "'had_incomplete'"]
      and all(isinstance(_v, ast.Call) and isinstance(_v.func, ast.Name) and _v.func.id == "bool" for _v in _pe_rets[0].value.values))
_pe_finally_close = [_n for _t in ast.walk(_pe_tree) if isinstance(_t, ast.Try) for _s in _t.finalbody for _n in ast.walk(_s)
                     if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute) and _n.func.attr == "close"]
check("7m das Sitzungs-Log wird im finally geschlossen (auch nach einem Abbruch)", len(_pe_finally_close) == 1)
_pe_mask = [_n.lineno for _n in ast.walk(_pe_tree) if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Name) and _n.func.id == "_mask_root_handlers"]
_pe_start = [_n.lineno for _n in ast.walk(_pe_tree) if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute) and _n.func.attr == "start"]
check("7m der Einstieg maskiert die Handler (ein Aufruf), startet danach das Sitzungs-Log (ein Aufruf) und danach erst den Lauf",
      len(_pe_mask) == 1 and len(_pe_start) == 1 and len(_pe_run) == 1 and _pe_mask[0] < _pe_start[0] < _pe_run[0].lineno)
_sl_top = _m_top_imports(_sl_tree)
check("7m garmin_session_log.py lädt auf Modulebene nur datetime, logging, pathlib, re und shutil: " + ", ".join(_sl_top),
      _sl_top == ["datetime", "logging", "pathlib", "re", "shutil"])
check("7m garmin_redact wird im Sitzungs-Log-Blatt nur in start() importiert (nicht beim Import des Moduls)",
      _kw_funcs_importing(_sl_tree, "garmin_redact") == ["start"])
_sl_names = _m_names(_sl_tree)
check("7m das Blatt kennt weder Einstellung noch Umgebung noch Schlüsselweg: " + ", ".join(sorted(_sl_names & _SL_FORBIDDEN)),
      not (_sl_names & _SL_FORBIDDEN))
check("7m das Blatt setzt den RedactFilter vor addHandler",
      _sl_src.index("handler.addFilter(redact.RedactFilter())") < _sl_src.index("logging.getLogger().addHandler(handler)"))


def _m_users(source, name):
    """Nennt diese Quelle das Modul `name` (import, from-Import, Alias, Text wie bei importlib oder script_path)?"""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import) and any(a.name in (name, "garmin." + name) for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and (node.module in (name, "garmin." + name) or any(a.name == name for a in node.names)):
            return True
        if isinstance(node, ast.Constant) and node.value in (name, name + ".py"):
            return True
    return False


check("7m der Finder erkennt Import, from-Import, Alias, Text (importlib, script_path) und lässt fremde Namen in Ruhe",
      all(_m_users(_s, "garmin_session_log") for _s in ("import garmin_session_log\n", "from garmin import garmin_session_log\n",
                                                       "from garmin_session_log import start\n", "x = 'garmin_session_log.py'\n"))
      and not _m_users("x = my_garmin_session_log()\ny = 'garmin/garmin_session_log.py'\n", "garmin_session_log"))
_m_hits = {"garmin_session_log": [], "garmin_personal_entry": []}
_m_scanned = 0
for _p in sorted(_ROOT.rglob("*.py")):
    _rp = _p.relative_to(_ROOT).parts
    if _rp[0] in _ATOMIC_SKIP_TOP or any(part == "__pycache__" or part.startswith(".") for part in _rp):
        continue
    if "/".join(_rp) in (_PE_REL, _SL_REL):
        continue
    _m_scanned += 1
    _m_src = _p.read_text(encoding="utf-8")
    for _name in _m_hits:
        if _m_users(_m_src, _name):
            _m_hits[_name].append("/".join(_rp))
check("7m die Wächter-Suche hat die Produktivdateien wirklich gelesen (nicht ins Leere)", _m_scanned > 50)
check("7m nur der Einstieg (hier ausgenommen) und der Ablauf des Force-Refetch (P6f-1, bewusst der zweite Nutzer) nennen das Sitzungs-Log-Blatt "
      "(der Collector behält seine eigene Kopie): "
      + ", ".join(_m_hits["garmin_session_log"]), _m_hits["garmin_session_log"] == ["garmin/garmin_personal_force_run.py"])
check("7m genau zwei Programmteile nennen den Einstieg: der B-Weg in app/outputs/sync.py (Unterprozess) und der Tageslauf in "
      "scheduler/daily_update.py (im selben Prozess, 7o): "
      + ", ".join(_m_hits["garmin_personal_entry"]),
      _m_hits["garmin_personal_entry"] == ["app/outputs/sync.py", "scheduler/daily_update.py"])
check("7m Manifest: beide Dateien stehen im Manifest mit ihren Markern und im Code, beide Tests laufen im Runner",
      all(_f in build_manifest.SHARED_SCRIPTS for _f in (_PE_REL, _SL_REL))
      and "def main" in build_manifest.SCRIPT_SIGNATURES_BASE.get(_PE_REL, []) and "def main" in _pe_src
      and "def start" in build_manifest.SCRIPT_SIGNATURES_BASE.get(_SL_REL, []) and "def start" in _sl_src
      and "class SessionLog" in build_manifest.SCRIPT_SIGNATURES_BASE.get(_SL_REL, []) and "class SessionLog" in _sl_src
      and all(("tests/" + _t) in (_ROOT / "run_tests.ps1").read_text(encoding="utf-8") for _t in ("test_session_log.py", "test_personal_entry.py")))


# -- 7n. Sync Garmin in Variante B (P6e-2): ein Weg zum Einstieg, keine Schritte von Variante A, kein Schlüsselweg ----------
section("7n. app/outputs/sync.py: der B-Weg startet nur den Personal-Einstieg (Zugangsdaten leer, Datenordner vorher), kein Schlüsselweg")
_sy_src = (_ROOT / "app/outputs/sync.py").read_text(encoding="utf-8")
_sy_tree = ast.parse(_sy_src)
_sy_funcs = {_n.name: _n for _n in ast.walk(_sy_tree) if isinstance(_n, ast.FunctionDef)}
_sy_rc, _sy_pb = _sy_funcs.get("run_collector"), _sy_funcs.get("_run_personal_sync")
check("7n run_collector und _run_personal_sync sind da", _sy_rc is not None and _sy_pb is not None)


def _sy_names(node):
    return ({_n.id for _n in ast.walk(node) if isinstance(_n, ast.Name)}
            | {_n.attr for _n in ast.walk(node) if isinstance(_n, ast.Attribute)})


def _sy_calls(node, attr):
    return [_c for _c in ast.walk(node) if isinstance(_c, ast.Call) and isinstance(_c.func, ast.Attribute) and _c.func.attr == attr]


_sy_route = _sy_calls(_sy_rc, "route")
_sy_first = min((_c.lineno for _c in ast.walk(_sy_rc) if isinstance(_c, ast.Call)
                 and not (isinstance(_c.func, ast.Attribute) and _c.func.attr == "route")), default=10 ** 9)
check("7n run_collector entscheidet zuerst über a_only_guard.route (ein Aufruf, vor jedem anderen Aufruf, kein blocked)",
      len(_sy_route) == 1 and _sy_route[0].lineno < _sy_first and not _sy_calls(_sy_rc, "blocked"))
_sy_to_pb = [_c for _c in ast.walk(_sy_rc) if isinstance(_c, ast.Call) and isinstance(_c.func, ast.Name) and _c.func.id == "_run_personal_sync"]
check("7n run_collector ruft _run_personal_sync genau einmal, nach der Entscheidung und mit return",
      len(_sy_to_pb) == 1 and _sy_to_pb[0].lineno > _sy_route[0].lineno
      and any(isinstance(_n, ast.Return) and _n.value is _sy_to_pb[0] for _n in ast.walk(_sy_rc)))
_sy_runs = _sy_calls(_sy_pb, "_run")
check("7n der B-Weg ruft _run genau einmal, mit dem Einstieg als Skript",
      len(_sy_runs) == 1 and len(_sy_runs[0].args) == 1 and isinstance(_sy_runs[0].args[0], ast.Constant)
      and _sy_runs[0].args[0].value == "garmin_personal_entry.py")
_sy_kw = {_k.arg: _k.value for _k in _sy_runs[0].keywords} if _sy_runs else {}
check("7n der B-Weg übergibt nur enable_stop=True, env_overrides, on_success und on_done: " + ", ".join(sorted(_sy_kw)),
      sorted(_sy_kw) == ["enable_stop", "env_overrides", "on_done", "on_success"]
      and isinstance(_sy_kw["enable_stop"], ast.Constant) and _sy_kw["enable_stop"].value is True)
_sy_ov = _sy_kw.get("env_overrides")
check("7n env_overrides leert genau GARMIN_EMAIL und GARMIN_PASSWORD (das Garmin-Konto erreicht den Lauf nicht)",
      isinstance(_sy_ov, ast.Dict) and len(_sy_ov.keys) == 2
      and sorted(_k.value for _k in _sy_ov.keys if isinstance(_k, ast.Constant)) == ["GARMIN_EMAIL", "GARMIN_PASSWORD"]
      and all(isinstance(_v, ast.Constant) and _v.value == "" for _v in _sy_ov.values))
_sy_apply = _sy_calls(_sy_pb, "apply_base_dir")
check("7n der Datenordner wird vor dem Start gesetzt (archive_env.apply_base_dir, ein Aufruf, vor _run)",
      len(_sy_apply) == 1 and bool(_sy_runs) and _sy_apply[0].lineno < _sy_runs[0].lineno
      and isinstance(_sy_apply[0].func.value, ast.Name) and _sy_apply[0].func.value.id == "archive_env")
_sy_done = next((_n for _n in ast.walk(_sy_pb) if isinstance(_n, ast.FunctionDef) and _n.name == "_done"), None)
_sy_live = [_c for _c in ast.walk(_sy_pb) if isinstance(_c, ast.Call) and isinstance(_c.func, ast.Name) and _c.func.id == "run_live_fetch"]
_sy_live_if = [_n for _n in ast.walk(_sy_done) if isinstance(_n, ast.If)
               and any(_c is _x for _x in ast.walk(_n) for _c in _sy_live)] if _sy_done else []
check("7n der Live-Abruf folgt genau einmal, im Done-Weg, nur nach Erfolg und ohne Stopp",
      len(_sy_live) == 1 and len(_sy_live_if) == 1
      and ast.unparse(_sy_live_if[0].test) == "succeeded and app._sync_stopped is not True")
_sy_forbidden = {"_run_connection_test", "_run_live_fetch", "_timer_stop", "_timer_active", "_panel_timer",
                 "_panel_connection", "QMessageBox", "_check_raw_backfill_popup", "_check_failed_days_popup",
                 "_check_schema_migration", "_check_resting_hr_repair", "_check_device_repair", "_check_prediction_repair",
                 "_check_body_battery_repair",
                 "_check_prediction_catchup", "_check_track_migration", "_check_bulk_rebuild", "refresh_failed",
                 "threading", "os", "environ", "Thread"}
_sy_forbidden |= {"importlib", "subprocess", "keyring", "load_key", "store_key", "key_info"}
_sy_doc = _sy_pb.body[0].value if (_sy_pb.body and isinstance(_sy_pb.body[0], ast.Expr) and isinstance(_sy_pb.body[0].value, ast.Constant)) else None
_sy_consts = {_n.value for _n in ast.walk(_sy_pb) if isinstance(_n, ast.Constant) and isinstance(_n.value, str) and _n is not _sy_doc}
check("7n der B-Weg liest weder E-Mail noch Passwort aus den Einstellungen und nennt den Collector nicht: "
      + ", ".join(sorted(_sy_consts & {"email", "password", "garmin_collector.py"})),
      not (_sy_consts & {"email", "password", "garmin_collector.py"}))
_sy_isrun = _sy_calls(_sy_pb, "_is_running")
check("7n der B-Weg prüft auf einen laufenden Lauf vor dem Datenordner (kein Neuladen von garmin_config unter einem Lauf)",
      len(_sy_isrun) == 1 and bool(_sy_apply) and _sy_isrun[0].lineno < _sy_apply[0].lineno)
check("7n der B-Weg nennt keinen Schritt von Variante A, keinen Thread und schreibt keine Umgebung: "
      + ", ".join(sorted(_sy_names(_sy_pb) & _sy_forbidden)), not (_sy_names(_sy_pb) & _sy_forbidden))
_sy_bad = [_w for _w in ("garmin_personal_key", "garmin_personal_api", "garmin_personal_orchestrator", "keyring", "store_key",
                         "key_info") if _w in _sy_src]
check("7n sync.py nennt weder Schlüsselmodul noch Personal-API noch Schlüsselbund: " + ", ".join(_sy_bad), _sy_bad == [])
check("7n der Einstieg steht genau einmal in sync.py, der Collector genau zweimal (Variante A)",
      _sy_src.count("garmin_personal_entry.py") == 1 and _sy_src.count('"garmin_collector.py"') == 2)
_ao_src = (_ROOT / "app/a_only_guard.py").read_text(encoding="utf-8")
_ao_tree = ast.parse(_ao_src)
_ao_route = next((_n for _n in _ao_tree.body if isinstance(_n, ast.FunctionDef) and _n.name == "route"), None)
check("7n a_only_guard.route gibt es, ohne Importe auf Modulebene, mit build_variant nur lazy, ohne Qt und ohne Log außer der festen Zeile",
      _ao_route is not None and not [_n for _n in _ao_tree.body if isinstance(_n, (ast.Import, ast.ImportFrom))]
      and any(isinstance(_n, ast.Import) and _n.names[0].name == "build_variant" for _n in ast.walk(_ao_route))
      and "PyQt6" not in _ao_src and _ao_src.count("_UNKNOWN_VARIANT_LINE") == 3)
_ph_src = (_ROOT / "app/panel_home.py").read_text(encoding="utf-8")
_ph_tree = ast.parse(_ph_src)
_ph_f = {_n.name: _n for _n in ast.walk(_ph_tree) if isinstance(_n, ast.FunctionDef)}
_ph_d, _ph_u = _ph_f.get("_on_daily_sync"), _ph_f.get("_on_update_live")
_ph_dr = _sy_calls(_ph_d, "route") if _ph_d else []
_ph_gap = _sy_calls(_ph_d, "_detect_gap") if _ph_d else []
check("7n Daily Sync entscheidet die Variante vor der Lückenprüfung, der Lückendialog gilt nur für A, der Knopf wird bei False wieder frei",
      len(_ph_dr) == 1 and len(_ph_gap) == 1 and _ph_dr[0].lineno < _ph_gap[0].lineno
      and 'if route == "A" and gap > 7:' in _ph_src
      and "if not self._app._panel_outputs._run_collector(on_done=_on_garmin_done):" in _ph_src)
_ph_ub = _sy_calls(_ph_u, "route") if _ph_u else []
_ph_ul = _sy_calls(_ph_u, "_log") if _ph_u else []
check("7n Update Live entscheidet die Variante vor der Statuszeile (nur A, B meldet sich nach seinen Prüfungen)",
      len(_ph_ub) == 1 and len(_ph_ul) == 1 and _ph_ub[0].lineno < _ph_ul[0].lineno)
_sy_lf = _sy_funcs["run_live_fetch"]
_sy_lf_run, _sy_lf_apply = _sy_calls(_sy_lf, "_is_running"), _sy_calls(_sy_lf, "apply_base_dir")
check("7n run_live_fetch prüft in B auf einen laufenden Lauf, bevor es den Datenordner anwendet",
      len(_sy_calls(_sy_lf, "route")) == 1 and len(_sy_lf_run) == 1 and len(_sy_lf_apply) == 1
      and _sy_lf_run[0].lineno < _sy_lf_apply[0].lineno)
_app_src = (_ROOT / "garmin_app.py").read_text(encoding="utf-8")
_sa_src = (_ROOT / "garmin_app_standalone.py").read_text(encoding="utf-8")
check("7n beide _run-Wege mischen env_overrides nach dem Bau der Umgebung (sonst bliebe das Garmin-Konto im Lauf)",
      0 <= _app_src.index("_build_env_dict(") < _app_src.index("env.update(env_overrides)")
      and 0 <= _sa_src.index("_build_env_dict(") < _sa_src.index("env_dict.update(env_overrides)"))
check("7n der Test des B-Wegs läuft im Runner (run_tests.ps1)", "tests/test_personal_sync.py" in (_ROOT / "run_tests.ps1").read_text(encoding="utf-8"))
check("7n Manifest: der Marker von route steht im Manifest und im Code",
      "def route" in build_manifest.SCRIPT_SIGNATURES_BASE.get("app/a_only_guard.py", []) and "def route" in _ao_src)


# -- 7o. Der Tageslauf in Variante B (P6e-3b): die Variante einmal gefragt, die A-Schritte nur in A, der Personal-Lauf ohne Schlüsselweg ----
section("7o. daily_update.py: B ohne E-Mail, Passwort, Hinweise, Lückenerkennung und Versionsprüfung; der Personal-Lauf ohne Schlüsselweg")
# main() fragt die Variante einmal (`personal`) vor allem anderen; alles, was nur Variante A hat, steht auf der A-Seite einer Bedingung über
# `personal`; der Personal-Lauf lädt garmin_config neu, ruft den Einstieg und loggt nur feste Texte und Typnamen.
_du_src = (_ROOT / "scheduler/daily_update.py").read_text(encoding="utf-8")
_du_tree = ast.parse(_du_src)
_du_funcs = {_n.name: _n for _n in _du_tree.body if isinstance(_n, ast.FunctionDef)}
_du_main = _du_funcs["main"]
_du_par = {_c: _n for _n in ast.walk(_du_main) for _c in ast.iter_child_nodes(_n)}


def _du_calls(root, name):
    return [_n for _n in ast.walk(root) if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Name) and _n.func.id == name]


def _du_side(call):
    """"A" oder "B": auf welcher Seite der nächsten Bedingung über `personal` steht der Aufruf? Sonst None."""
    node = call
    while node in _du_par:
        parent = _du_par[node]
        if isinstance(parent, (ast.If, ast.IfExp)):
            test = parent.test
            body = parent.body if isinstance(parent.body, list) else [parent.body]
            orelse = parent.orelse if isinstance(parent.orelse, list) else [parent.orelse]
            if isinstance(test, ast.Name) and test.id == "personal":
                if node in body:
                    return "B"
                if node in orelse:
                    return "A"
            if (isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not) and isinstance(test.operand, ast.Name)
                    and test.operand.id == "personal"):
                if node in body:
                    return "A"
                if node in orelse:
                    return "B"
        node = parent
    return None


_du_a_only = ("_load_password", "_detect_gap", "_check_resting_hr_repair", "_check_track_migration",
              "_check_device_repair", "_check_prediction_repair", "_check_body_battery_repair", "_check_prediction_catchup")
check("7o main() ruft jeden Schritt, den nur Variante A hat, genau einmal und nur auf der A-Seite einer Bedingung über `personal`: "
      + ", ".join(f"{_f}={len(_du_calls(_du_main, _f))}/{_du_side(_du_calls(_du_main, _f)[0]) if _du_calls(_du_main, _f) else '-'}" for _f in _du_a_only),
      all(len(_du_calls(_du_main, _f)) == 1 and _du_side(_du_calls(_du_main, _f)[0]) == "A" for _f in _du_a_only))
_du_version = _du_calls(_du_main, "_check_version")
check("7o die Versionsprüfung läuft genau einmal und in beiden Varianten (v1.7.9.8), auf keiner Seite von `personal`",
      len(_du_version) == 1 and _du_side(_du_version[0]) is None)
_du_saved = _du_calls(_du_main, "_settings_saved")
check("7o die Prüfung der gespeicherten Einstellungen läuft genau einmal und nur in B", len(_du_saved) == 1 and _du_side(_du_saved[0]) == "B")
_du_isp = _du_calls(_du_main, "_is_personal")
_du_load = _du_calls(_du_main, "_load_settings")
_du_try = next((_n for _n in ast.walk(_du_main) if isinstance(_n, ast.Try) and any(_c is _du_isp[0] for _x in _n.body for _c in ast.walk(_x))), None) \
    if _du_isp else None
check("7o die Variante wird in main() genau einmal gefragt, vor den Einstellungen, jede Ausnahme (Exception) endet mit return 3",
      len(_du_isp) == 1 and len(_du_load) == 1 and _du_isp[0].lineno < _du_load[0].lineno and _du_try is not None
      and len(_du_try.handlers) == 1 and ast.unparse(_du_try.handlers[0].type) == "Exception"
      and any(isinstance(_r, ast.Return) and isinstance(_r.value, ast.Constant) and _r.value.value == 3
              for _x in _du_try.handlers[0].body for _r in ast.walk(_x))
      and _du_try.handlers[0].name is None)
_du_env = _du_calls(_du_main, "_build_env")
_du_env_arg = _du_env[0].args[0] if len(_du_env) == 1 and _du_env[0].args else None
check("7o _build_env wird einmal gerufen, das Konto bekommt es nur in A (B: email leer)",
      isinstance(_du_env_arg, ast.IfExp) and isinstance(_du_env_arg.test, ast.Name) and _du_env_arg.test.id == "personal"
      and isinstance(_du_env_arg.body, ast.Dict) and any(isinstance(_k, ast.Constant) and _k.value == "email" for _k in _du_env_arg.body.keys)
      and any(isinstance(_v, ast.Constant) and _v.value == "" for _v in _du_env_arg.body.values)
      and isinstance(_du_env_arg.orelse, ast.Name) and _du_env_arg.orelse.id == "s")
check("7o auto_migrate gilt in B nicht", _du_src.count("and not personal   # B does not migrate summaries") == 1)
_du_ip = _du_funcs["_is_personal"]
check("7o _is_personal fängt nichts ab und ruft nur is_personal_variant (ein unbekanntes ValueError geht an main, nie ein stilles False)",
      not [_n for _n in ast.walk(_du_ip) if isinstance(_n, (ast.Try, ast.ExceptHandler))]
      and len([_n for _n in ast.walk(_du_ip) if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute)
               and _n.func.attr == "is_personal_variant"]) == 1)
_du_log_names = set()
for _n in ast.walk(_du_main):
    if (isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute) and isinstance(_n.func.value, ast.Name)
            and _n.func.value.id == "log"):
        for _a in list(_n.args) + [_k.value for _k in _n.keywords]:
            for _m in ast.walk(_a):
                if isinstance(_m, ast.Name):
                    _du_log_names.add(_m.id)
                if isinstance(_m, ast.Attribute):
                    _du_log_names.add(_m.attr)
_du_log_bad = sorted(_du_log_names & {"s", "env", "os", "environ", "password", "outcome", "settings", "secret", "key"})
check("7o main() loggt weder die Einstellungen noch die Umgebung noch das Passwort (kein Name davon in einem log-Aufruf): " + ", ".join(_du_log_bad),
      _du_log_bad == [])
_du_ps = _du_funcs["_run_personal_sync"]
_du_ps_src = ast.get_source_segment(_du_src, _du_ps)
_du_ps_bad = [_w for _w in ("keyring", "garmin_personal_key", "_load_password", "KEYRING", "GARMIN_EMAIL", "GARMIN_PASSWORD", "key_info",
                            "store_key", "garmin_api", "garmin_collector") if _w in _du_ps_src]
check("7o _run_personal_sync nennt weder Schlüsselbund noch Schlüsselmodul noch Konto noch Build A: " + ", ".join(_du_ps_bad), _du_ps_bad == [])
_du_reload = [_n for _n in ast.walk(_du_tree) if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute) and _n.func.attr == "reload"]
_du_rl_calls = {_f: [_n.lineno for _n in ast.walk(_du_funcs[_f]) if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Name)
                     and _n.func.id == "_reload_config"] for _f in ("_run_personal_sync", "_run_garmin_sync")}
_du_entry_imp = [_n for _n in ast.walk(_du_ps) if isinstance(_n, ast.Import) and any(_a.name == "garmin_personal_entry" for _a in _n.names)]
check("7o daily_update lädt garmin_config an genau einer Stelle neu (_reload_config), der Personal-Lauf ruft sie einmal vor dem Import des Einstiegs",
      len(_du_reload) == 1 and any(_n is _du_reload[0] for _n in ast.walk(_du_funcs["_reload_config"]))
      and len(_du_rl_calls["_run_personal_sync"]) == 1 and len(_du_entry_imp) == 1
      and _du_rl_calls["_run_personal_sync"][0] < _du_entry_imp[0].lineno)
_du_fv = [_n for _n in ast.walk(_du_ps) if isinstance(_n, ast.FormattedValue)]
check("7o im Personal-Lauf steht in jedem f-String nur ein Typname (type(e).__name__) oder der Code von SystemExit (e.code), nie e selbst",
      bool(_du_fv) and all(isinstance(_v.value, ast.Attribute) and _v.value.attr in ("__name__", "code") for _v in _du_fv))
_du_rg = _du_funcs["_run_garmin_sync"]
_du_rg_calls = [_n for _n in ast.walk(_du_rg) if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Name) and _n.func.id == "_run_personal_sync"]
_du_rg_isp = [_n for _n in ast.walk(_du_rg) if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute) and _n.func.attr == "is_personal_variant"]
_du_rg_coll = [_n for _n in ast.walk(_du_rg) if isinstance(_n, ast.Import) and any(_a.name == "garmin_collector" for _a in _n.names)]
check("7o _run_garmin_sync fragt die Variante, ruft den Personal-Lauf und erst danach den Collector (der Collector wird in B nicht einmal geladen)",
      len(_du_rg_calls) == 1 and len(_du_rg_isp) == 1 and len(_du_rg_coll) == 1
      and _du_rg_isp[0].lineno < _du_rg_calls[0].lineno < _du_rg_coll[0].lineno)
check("7o der Lauf der Variante A lädt garmin_config einmal neu, nach der Variantenfrage und vor dem Import des Collectors",
      len(_du_rl_calls["_run_garmin_sync"]) == 1
      and _du_rg_calls[0].lineno < _du_rl_calls["_run_garmin_sync"][0] < _du_rg_coll[0].lineno)
_du_entry_all = [_n for _n in ast.walk(_du_tree) if isinstance(_n, ast.Import) and any(_a.name == "garmin_personal_entry" for _a in _n.names)]
check("7o daily_update importiert den Einstieg an genau einer Stelle (in _run_personal_sync), nicht auf Modulebene", len(_du_entry_all) == 1
      and not [_n for _n in _du_tree.body if isinstance(_n, (ast.Import, ast.ImportFrom))
               and any(getattr(_a, "name", "") in ("garmin_personal_entry", "garmin_config") for _a in _n.names)])


# -- 7q. Der Ablauf des Personal-Force-Refetch (P6f-1): Sitzung vor Zugang, eine Sitzung zur Zeit, kein Schlüsselweg, keine eigenen Schreiber ----
section("7q. garmin_personal_force_run.py: erlaubte Importe, kein Schlüsselweg, kein Schreiben, Sitzung vor Zugang, Zugang vor Sitzungsende, eine Sitzung zur Zeit")
# Das Blatt legt Zugang, Sitzungs-Log und Zeilen-Handler um preview() und commit() der Bibliothek. Es liest den Schlüssel nicht selbst (PersonalApi tut es),
# schreibt nichts außer dem Sitzungs-Log (über das Sitzungs-Log-Blatt) und gibt in Meldungen und Logzeilen nur feste Texte, Typnamen, Zahlen und Tage aus.
_FR_REL = "garmin/garmin_personal_force_run.py"
_fr_src = (_ROOT / _FR_REL).read_text(encoding="utf-8")
_fr_tree = ast.parse(_fr_src)
_FR_FORBIDDEN = {"print", "os", "environ", "keyring", "garmin_personal_key", "garmin_api", "garmin_collector", "garminconnect", "get_key", "load_key",
                 "store_key", "clear_key", "key_info", "subprocess", "shutil", "input", "getpass", "setattr", "eval", "exec", "__import__", "importlib",
                 "QUALITY_LOCK", "garmin_quality", "garmin_personal_lock", "garmin_writer", "garmin_personal_writer", "try_lock", "write_text",
                 "write_bytes", "unlink", "mkdir", "rmtree", "finish_days", "PyQt6", "QtCore", "QtWidgets"}
_fr_top = _m_top_imports(_fr_tree)
check("7q das Blatt lädt auf Modulebene nur Standardbibliothek, garmin_config, die Bibliothek, den Zugang, den Orchestrator, garmin_redact und das Sitzungs-Log-Blatt: "
      + ", ".join(_fr_top), _fr_top == ["datetime", "garmin_config", "garmin_personal_api", "garmin_personal_force", "garmin_personal_orchestrator",
                                         "garmin_redact", "garmin_session_log", "logging", "threading"])
_fr_names = _m_names(_fr_tree)
check("7q das Blatt nennt kein print, keine Umgebung, keinen Schlüsselbund, kein Schlüsselmodul, nichts von Build A, keine Sperre, kein Qualitätslog, keinen Schreiber, kein Qt: "
      + ", ".join(sorted(_fr_names & _FR_FORBIDDEN)), not (_fr_names & _FR_FORBIDDEN))
check("7q kein open als Name (die Sitzung wird mit session.open() geöffnet, das Blatt öffnet keine Datei selbst)",
      not any(isinstance(_n, ast.Name) and _n.id == "open" for _n in ast.walk(_fr_tree)))


def _fr_calls(node, attr=None, name=None):
    out = []
    for _c in ast.walk(node):
        if not isinstance(_c, ast.Call):
            continue
        if attr is not None and isinstance(_c.func, ast.Attribute) and _c.func.attr == attr:
            out.append(_c)
        if name is not None and isinstance(_c.func, ast.Name) and _c.func.id == name:
            out.append(_c)
    return out


_fr_funcs = {_n.name: _n for _n in ast.walk(_fr_tree) if isinstance(_n, ast.FunctionDef)}
_fr_api = _fr_calls(_fr_tree, attr="PersonalApi")
check("7q PersonalApi wird genau einmal gebaut, in _open_access, mit max_calls aus orch.call_budget",
      len(_fr_api) == 1 and _fr_api[0] in _fr_calls(_fr_funcs["_open_access"], attr="PersonalApi")
      and [_k.arg for _k in _fr_api[0].keywords] == ["max_calls"] and "orch.call_budget(" in ast.unparse(_fr_api[0]))
_fr_prev, _fr_comm = _fr_calls(_fr_tree, attr="preview"), _fr_calls(_fr_tree, attr="commit")
check("7q preview() und commit() der Bibliothek werden je genau einmal gerufen, preview in _preview_session, commit in _commit_session",
      len(_fr_prev) == 1 and _fr_prev[0] in _fr_calls(_fr_funcs["_preview_session"], attr="preview")
      and len(_fr_comm) == 1 and _fr_comm[0] in _fr_calls(_fr_funcs["_commit_session"], attr="commit"))


def _fr_line(node, attr):
    _l = [_c.lineno for _c in _fr_calls(node, attr=attr)]
    return _l[0] if len(_l) == 1 else None


def _fr_name_line(node, name):
    _l = [_c.lineno for _c in _fr_calls(node, name=name)]
    return _l[0] if len(_l) == 1 else None


_fr_ps, _fr_cs = _fr_funcs["_preview_session"], _fr_funcs["_commit_session"]
_fr_open_p, _fr_acc_p, _fr_pv = _fr_line(_fr_ps, "open"), _fr_name_line(_fr_ps, "_open_access"), _fr_line(_fr_ps, "preview")
_fr_open_c, _fr_cm = _fr_line(_fr_cs, "open"), _fr_line(_fr_cs, "commit")
check("7q die Vorschau öffnet die Sitzung, baut dann den Zugang und holt dann die Tage",
      None not in (_fr_open_p, _fr_acc_p, _fr_pv) and _fr_open_p < _fr_acc_p < _fr_pv)
check("7q der Commit öffnet die Sitzung, bevor er die Bibliothek ruft", None not in (_fr_open_c, _fr_cm) and _fr_open_c < _fr_cm)


def _fr_finally(node):
    for _t in ast.walk(node):
        if isinstance(_t, ast.Try) and _t.finalbody:
            return [ast.unparse(_s) for _s in _t.finalbody]
    return []


check("7q die Vorschau schließt im finally zuerst den Zugang und danach, auch nach einem Abbruch beim Schließen, die Sitzung (verschachteltes try/finally)",
      _fr_finally(_fr_ps) == ["try:\n    _close_api(api)\nfinally:\n    session.close(had_errors, had_incomplete)"])
check("7q der Commit schließt im finally die Sitzung", _fr_finally(_fr_cs) == ["session.close(had_errors, had_incomplete)"])
check("7q ein Abbruch (BaseException) räumt auf (halb offene Sitzung) oder setzt had_errors und geht danach weiter nach oben: genau drei bloße raise, sonst kein raise im Blatt",
      [_r.exc for _r in ast.walk(_fr_tree) if isinstance(_r, ast.Raise)] == [None, None, None])
_fr_act = [_n for _n in _fr_tree.body if isinstance(_n, ast.Assign) and any(isinstance(_t, ast.Name) and _t.id == "_ACTIVE" for _t in _n.targets)]
check("7q _ACTIVE ist auf Modulebene eine threading.Lock", len(_fr_act) == 1 and ast.unparse(_fr_act[0].value) == "threading.Lock()")
_fr_acq = [_c for _c in _fr_calls(_fr_tree, attr="acquire")]
_fr_rel = [_c for _c in _fr_calls(_fr_tree, attr="release")]
check("7q die Sitzungs-Sperre wird ohne Warten genommen (blocking=False) und je einmal in run_preview und run_commit im finally freigegeben",
      len(_fr_acq) == 2 and all([_k.arg for _k in _c.keywords] == ["blocking"] and ast.unparse(_c.keywords[0].value) == "False" for _c in _fr_acq)
      and _fr_finally(_fr_funcs["run_preview"]) == ["_ACTIVE.release()"] and _fr_finally(_fr_funcs["run_commit"]) == ["_ACTIVE.release()"]
      and len(_fr_rel) == 2)
_fr_priv = {_n.attr for _n in ast.walk(_fr_tree) if isinstance(_n, ast.Attribute) and isinstance(_n.value, ast.Name)
            and _n.value.id in ("pforce", "orch", "papi", "session_log", "redact", "cfg") and _n.attr.startswith("_")}
check("7q das Blatt greift auf keinen privaten Namen einer anderen Datei zu außer der einen Abbildung der Stopp-Wörter (pforce._stop_reason): "
      + ", ".join(sorted(_fr_priv)), _fr_priv == {"_stop_reason"})
_fr_str = _fr_calls(_fr_tree, name="str")
_fr_str_ok = [_h for _h in ast.walk(_fr_funcs["_open_access"]) if isinstance(_h, ast.ExceptHandler)
              and any(_c in _fr_str for _c in ast.walk(_h) if isinstance(_c, ast.Call))]
check("7q str(Fehler) steht nur in den zwei Handlern von _open_access für PersonalStopError und PersonalApiError (feste Texte des Zugangs)",
      len(_fr_str) == 2 and len(_fr_str_ok) == 2
      and sorted(ast.unparse(_h.type) for _h in _fr_str_ok) == ["papi.PersonalApiError", "papi.PersonalStopError"])
_fr_parent = {}
for _p in ast.walk(_fr_tree):
    for _ch in ast.iter_child_nodes(_p):
        _fr_parent[_ch] = _p
_fr_bad_e = []
for _h in ast.walk(_fr_tree):
    if isinstance(_h, ast.ExceptHandler) and _h.name and _h.type is not None and ast.unparse(_h.type) == "Exception":
        for _n in ast.walk(_h):
            if isinstance(_n, ast.Name) and _n.id == _h.name:
                _par = _fr_parent.get(_n)
                if not (isinstance(_par, ast.Call) and isinstance(_par.func, ast.Name) and _par.func.id == "type"):
                    _fr_bad_e.append(_n.lineno)
check("7q bei jedem allgemeinen Fehler (except Exception as e) wird nur sein Typname gebraucht, nie sein Text: Zeilen " + ", ".join(map(str, _fr_bad_e)), _fr_bad_e == [])
_fr_logs = [_c for _c in ast.walk(_fr_tree) if isinstance(_c, ast.Call) and (
    (isinstance(_c.func, ast.Attribute) and isinstance(_c.func.value, ast.Name) and _c.func.value.id == "log")
    or (isinstance(_c.func, ast.IfExp)))]
_FR_LOG_OK = {"e", "type", "out", "text", "handler", "_TXT_CALLBACK", "severe", "log", "__name__", "failures", "first_failure", "format"}
_fr_log_names = set()
for _c in _fr_logs:
    for _a in _c.args:
        _fr_log_names |= {_n.id for _n in ast.walk(_a) if isinstance(_n, ast.Name)} | {_n.attr for _n in ast.walk(_a) if isinstance(_n, ast.Attribute)}
check("7q in den Logaufrufen stehen nur feste Texte, Typnamen, Zahlen und die Meldung des Blatts, nie Ergebnisse, Antworten, Tage oder der Zugang: "
      + ", ".join(sorted(_fr_log_names - _FR_LOG_OK)), len(_fr_logs) >= 10 and _fr_log_names <= _FR_LOG_OK)
check("7q der Zeilen-Handler trägt einen RedactFilter und schützt sich gegen den Wiedereintritt",
      "self.addFilter(redact.RedactFilter())" in _fr_src and "if self._busy:" in _fr_src and "self._busy = True" in _fr_src and "self._busy = False" in _fr_src)
_fr_session_open = _fr_src.index("session_log.start(cfg.LOG_RECENT_DIR, cfg.LOG_FAIL_DIR, SESSION_LOG_PREFIX)")
check("7q das Sitzungs-Log wird mit den Ordnern aus garmin_config zur Aufrufzeit geöffnet (nicht beim Import), das Präfix ist personal_force",
      _fr_session_open > 0 and 'SESSION_LOG_PREFIX = "personal_force"' in _fr_src
      and "session_log.start(" not in "".join(ast.unparse(_n) for _n in _fr_tree.body if not isinstance(_n, (ast.FunctionDef, ast.ClassDef, ast.Expr))))
_fr_orch_src = (_ROOT / "garmin/garmin_personal_orchestrator.py").read_text(encoding="utf-8")
_fr_cb = next((_n for _n in ast.parse(_fr_orch_src).body if isinstance(_n, ast.FunctionDef) and _n.name == "call_budget"), None)
check("7q call_budget im Orchestrator ist eine reine Weitergabe an _call_budget (eine Formel, zwei Namen)",
      _fr_cb is not None and [ast.unparse(_s) for _s in _fr_cb.body if not isinstance(_s, ast.Expr)] == ["return _call_budget(day_count)"])
check("7q Manifest und Runner: beide Marker des Blatts und call_budget stehen im Manifest und im Code, der Test läuft im Runner und steht in der Liste der Skript-Tests",
      _FR_REL in build_manifest.SHARED_SCRIPTS
      and all(_m in build_manifest.SCRIPT_SIGNATURES_BASE.get(_FR_REL, []) and _m in _fr_src for _m in ("def run_preview", "def run_commit"))
      and "def call_budget" in build_manifest.SCRIPT_SIGNATURES_BASE.get("garmin/garmin_personal_orchestrator.py", []) and "def call_budget" in _fr_orch_src
      and "tests/test_personal_force_run.py" in (_ROOT / "run_tests.ps1").read_text(encoding="utf-8")
      and '"test_personal_force_run.py"' in (_ROOT / "tests/conftest.py").read_text(encoding="utf-8"))


# -- 7r. Der Force-Refetch der Variante B (P6f-2): das einzige Blatt, das die Dialoge an den Ablauf des Blatts hängt ----------------------
section("7r. app/outputs/force_refetch_personal.py: Importe, Blatt nur lazy, kein Schlüsselweg, kein Handler-Tausch, nur feste Texte, Reihenfolge, fadensichere Zeilen")
# Die Dialoge von Build A werden unverändert benutzt. Dieses Blatt hat keinen eigenen Zugang, liest und nennt den Schlüssel nie, tauscht keine Handler
# der App und schreibt nur feste Texte (von einer Ausnahme nur den Typnamen) in das Log und in die Dialoge.
_FP_REL = "app/outputs/force_refetch_personal.py"
_fp_src = (_ROOT / _FP_REL).read_text(encoding="utf-8")
_fp_tree = ast.parse(_fp_src)
_FP_FORBIDDEN = {"print", "os", "environ", "keyring", "garmin_personal_key", "garmin_api", "garmin_collector", "garminconnect", "get_key", "load_key",
                 "store_key", "clear_key", "key_info", "subprocess", "shutil", "input", "getpass", "setattr", "eval", "__import__", "importlib",
                 "QUALITY_LOCK", "garmin_quality", "garmin_personal_lock", "garmin_writer", "garmin_personal_writer", "garmin_personal_api",
                 "garmin_personal_force", "garmin_session_log", "garmin_redact", "handlers", "root", "addHandler", "removeHandler", "getLogger",
                 "write_text", "write_bytes", "unlink", "mkdir", "rmtree", "finish_days", "force_write_day", "str", "open", "traceback"}
_fp_imports = []
for _n in _fp_tree.body:
    if isinstance(_n, ast.Import):
        _fp_imports += [_a.name for _a in _n.names]
    elif isinstance(_n, ast.ImportFrom):
        _fp_imports.append("." * _n.level + (_n.module or "") + ":" + ",".join(sorted(_a.name for _a in _n.names)))
check("7r das Blatt lädt auf Modulebene nur threading, die Qt-Dialogklassen, archive_env und die drei Dialoge von Build A: " + " | ".join(sorted(_fp_imports)),
      sorted(_fp_imports) == sorted(["threading", "PyQt6.QtWidgets:QDialog,QMessageBox", "..:archive_env",
                                     "..dialog_force_refetch:ForceRefetchDialog,ForceRefetchProgressDialog,ForceRefetchReviewDialog"]))
_fp_names = _m_names(_fp_tree)
check("7r das Blatt nennt kein print, keine Umgebung, keinen Schlüsselbund, kein Schlüssel-, Zugangs-, Bibliotheks-, Schreiber- oder Qualitätsmodul, keine Sperre, "
      "keinen Logger, keine Handler, kein str() und kein open: " + ", ".join(sorted(_fp_names & _FP_FORBIDDEN)), not (_fp_names & _FP_FORBIDDEN))
_fp_lazy = []
for _fn in ast.walk(_fp_tree):
    if isinstance(_fn, ast.FunctionDef):
        for _i in ast.walk(_fn):
            if isinstance(_i, (ast.Import, ast.ImportFrom)):
                _fp_lazy.append((_fn.name, ast.unparse(_i)))
check("7r das Blatt des Ablaufs wird genau einmal und nur in _leaf() importiert (unter einem Namen, nur wenn der Ablauf läuft): " + str(_fp_lazy),
      _fp_lazy == [("_leaf", "import garmin_personal_force_run as leaf")])
_fp_funcs = {_n.name: _n for _n in ast.walk(_fp_tree) if isinstance(_n, ast.FunctionDef)}


def _fp_calls(node, attr):
    return [_c for _c in ast.walk(node) if isinstance(_c, ast.Call) and isinstance(_c.func, ast.Attribute) and _c.func.attr == attr]


_fp_all_pv, _fp_all_cm = _fp_calls(_fp_tree, "run_preview"), _fp_calls(_fp_tree, "run_commit")
check("7r run_preview wird genau einmal gerufen, im Faden (_worker), mit should_stop und on_line; run_commit genau einmal, im Hauptablauf, mit on_line",
      len(_fp_all_pv) == 1 and _fp_all_pv[0] in _fp_calls(_fp_funcs["_start_preview"], "run_preview")
      and sorted(_k.arg for _k in _fp_all_pv[0].keywords) == ["on_line", "should_stop"]
      and len(_fp_all_cm) == 1 and _fp_all_cm[0] in _fp_calls(_fp_funcs["run_personal_force_refetch"], "run_commit")
      and [_k.arg for _k in _fp_all_cm[0].keywords] == ["on_line"] and ast.unparse(_fp_all_cm[0].keywords[0].value) == "_commit_line(app)")
_fp_main = _fp_funcs["run_personal_force_refetch"]


def _fp_line(node, name):
    _l = [_c.lineno for _c in ast.walk(node) if isinstance(_c, ast.Call) and ((isinstance(_c.func, ast.Name) and _c.func.id == name)
                                                                              or (isinstance(_c.func, ast.Attribute) and _c.func.attr == name))]
    return _l[0] if len(_l) == 1 else None


_fp_apply, _fp_dlg, _fp_thr, _fp_rev = (_fp_line(_fp_main, "apply_base_dir"), _fp_line(_fp_main, "ForceRefetchDialog"),
                                        _fp_line(_fp_main, "_start_preview"), _fp_line(_fp_main, "ForceRefetchReviewDialog"))
_fp_commit_line = _fp_line(_fp_main, "run_commit")
check("7r Reihenfolge: Vorbedingungen, dann apply_base_dir, dann Auswahldialog, dann Faden, dann Prüfdialog, dann Commit",
      None not in (_fp_apply, _fp_dlg, _fp_thr, _fp_rev, _fp_commit_line) and _fp_apply < _fp_dlg < _fp_thr < _fp_rev < _fp_commit_line
      and [_c.lineno for _c in _fp_calls(_fp_main, "warning")][0] < _fp_apply)
_fp_join = [_c.lineno for _c in _fp_calls(_fp_main, "join")]
_fp_get = [_c.lineno for _c in ast.walk(_fp_main) if isinstance(_c, ast.Call) and ast.unparse(_c) == "holder.get('ret')"]
check("7r der Ablauf wartet mit join() ohne Zeitgrenze auf den Faden, bevor er sein Ergebnis liest, und der Faden ist ein daemon",
      len(_fp_join) == 1 and len(_fp_get) == 1 and _fp_join[0] < _fp_get[0]
      and [ast.unparse(_c) for _c in _fp_calls(_fp_main, "join")] == ["thread.join()"]
      and "threading.Thread(target=_worker, daemon=True)" in ast.unparse(_fp_funcs["_start_preview"]))
check("7r der Faden schließt den Fortschrittsdialog im finally (app._dispatch(progress_dlg.close)), auch nach einer Ausnahme",
      any(isinstance(_t, ast.Try) and [ast.unparse(_s) for _s in _t.finalbody] == ["app._dispatch(progress_dlg.close)"]
          for _t in ast.walk(_fp_funcs["_start_preview"])))
check("7r der Stopp-Knopf und das Schließen des Dialogs (X, Esc) setzen beide das Stopp-Ereignis",
      "progress_dlg.stop_requested.connect(stop_event.set)" in _fp_src and "progress_dlg.finished.connect(lambda *_: stop_event.set())" in _fp_src)
check("7r die Zeilen der Vorschau gehen durch app._dispatch (nicht blockierend), die des Commits durch _commit_line(app): im Hauptfaden app._log, sonst app._log_bg",
      "app._dispatch(lambda t=text: progress_dlg.append_log(t))" in ast.unparse(_fp_funcs["_start_preview"])
      and [ast.unparse(_c) for _c in _fp_calls(_fp_funcs["_commit_line"], "_log")] == ["app._log(text)"]
      and [ast.unparse(_c) for _c in _fp_calls(_fp_funcs["_commit_line"], "_log_bg")] == ["app._log_bg(text)"]
      and "threading.current_thread() is threading.main_thread()" in ast.unparse(_fp_funcs["_commit_line"]))
check("7r nach dem Zugangs-Stopp bleiben die geholten Tage im Ergebnis: ein nicht ok-Ergebnis ruft kein return vor dem Lesen der Tage",
      "if not ret[\"ok\"]:\n        app._log(_TXT_PREVIEW_NOT_OK.format(message=ret[\"message\"]))\n    results = ret[\"results\"]" in _fp_src.replace("\r\n", "\n"))
check("7r der Commit bekommt die ungefilterten Ergebnisse (results) und die bestätigten Tage (confirmed), nie die Liste des Prüfdialogs (offered)",
      [ast.unparse(_fp_all_cm[0].args[0]), ast.unparse(_fp_all_cm[0].args[1])] == ["results", "confirmed"])
_fp_handlers = [_h for _h in ast.walk(_fp_tree) if isinstance(_h, ast.ExceptHandler)]
_fp_bad_e = []
for _h in _fp_handlers:
    if _h.name:
        for _n in ast.walk(_h):
            if isinstance(_n, ast.Name) and _n.id == _h.name:
                if not any(isinstance(_p, ast.Call) and isinstance(_p.func, ast.Name) and _p.func.id == "type" and _n in _p.args for _p in ast.walk(_h)):
                    _fp_bad_e.append(_n.lineno)
check("7r von einer Ausnahme (except ... as e) wird nur der Typname gebraucht (type(e).__name__), nie der Text: Zeilen " + ", ".join(map(str, _fp_bad_e)), _fp_bad_e == [])


def _fp_fixed(node):
    if isinstance(node, ast.Name):
        return node.id.startswith("_TXT_")
    if isinstance(node, ast.IfExp):
        return _fp_fixed(node.body) and _fp_fixed(node.orelse)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        return _fp_fixed(node.func.value) and all(ast.unparse(_k.value) in ("type(e).__name__", "ret['message']", "out['message']", "entry.get('date')",
                                                                           "entry.get('error')") for _k in node.keywords)
    return False


_fp_log_calls = [_c for _c in ast.walk(_fp_main) if isinstance(_c, ast.Call) and isinstance(_c.func, ast.Attribute) and _c.func.attr == "_log"
                 and isinstance(_c.func.value, ast.Name) and _c.func.value.id == "app"]
check("7r jede eigene Zeile des Ablaufs ins Log des Fensters (die Zeilen des Blatts im Commit laufen durch _commit_line und sind dort maskiert) ist ein fester Text (_TXT_...) oder dessen format() mit nur Typname, Tag, Fehlerwort oder der Meldung des Blatts: "
      + str(len(_fp_log_calls)) + " Stellen", len(_fp_log_calls) >= 12 and all(_fp_fixed(_c.args[0]) for _c in _fp_log_calls))
_fp_users, _fp_leaf_users, _fp_scanned = [], [], 0
for _p in sorted(_ROOT.rglob("*.py")):
    _rp = _p.relative_to(_ROOT).parts
    if _rp[0] in _ATOMIC_SKIP_TOP or any(part == "__pycache__" or part.startswith(".") for part in _rp):
        continue
    _fp_scanned += 1
    _rel = "/".join(_rp)
    _s = _p.read_text(encoding="utf-8")
    if _rel != _FP_REL and _m_users(_s, "force_refetch_personal"):
        _fp_users.append(_rel)
    if _rel != "garmin/garmin_personal_force_run.py" and _m_users(_s, "garmin_personal_force_run"):
        _fp_leaf_users.append(_rel)
check("7r die Wächter-Suche hat die Produktivdateien wirklich gelesen (nicht ins Leere)", _fp_scanned > 50)
check("7r nur app/outputs/force_refetch.py nennt dieses Blatt (die Weiche), nur dieses Blatt nennt den Ablauf des Force-Refetch (P6f-1): "
      + ", ".join(_fp_users) + " | " + ", ".join(_fp_leaf_users),
      _fp_users == ["app/outputs/force_refetch.py"] and _fp_leaf_users == [_FP_REL])
check("7r Manifest und Runner: das Blatt steht im Manifest mit seinem Marker und im Code, sein Test läuft im Runner",
      _FP_REL in build_manifest.SHARED_SCRIPTS and "def run_personal_force_refetch" in build_manifest.SCRIPT_SIGNATURES_BASE.get(_FP_REL, [])
      and "def run_personal_force_refetch" in _fp_src
      and "tests/test_force_refetch_personal.py" in (_ROOT / "run_tests.ps1").read_text(encoding="utf-8"))


# -- 7i. Der Vorschritt "GARMIN_OUTPUT_DIR setzen, garmin_config neu laden": die Stellen sind festgenagelt (Helfer) --------
section("7i. GARMIN_OUTPUT_DIR wird in-process nur an den bekannten Stellen gesetzt; neuer Code ruft app/archive_env.apply_base_dir")
# Die 13 Stellen in app/ sind kopiert und laufen (Sync, Dashboards, Export, Timer ...); sie bleiben unverändert und werden später
# einzeln umgestellt. Dieser Wächter nagelt den Ist-Stand fest: eine weitere Stelle macht ihn rot und erzwingt eine Entscheidung
# (Helfer benutzen). Kindprozess-Umgebungen (env["GARMIN_OUTPUT_DIR"] in einem eigenen Wörterbuch) zählen nicht.
_ENV_WRITERS_EXPECTED = {
    "app/archive_env.py": 1,
    "app/garmin_app_controller.py": 2,
    "app/outputs/dashboards.py": 1,
    "app/outputs/export_auto.py": 1,
    "app/outputs/force_refetch.py": 1,
    "app/outputs/sync.py": 2,
    "app/panel_timer.py": 1,
    "app/popups/_dashboard_build.py": 2,
    "app/popups/_export_build.py": 1,
    "app/popups/capability_scan.py": 2,
    "clients/mcp_server.py": 1,
    "scheduler/daily_update.py": 1,
}


def _env_writes(source):
    """Anzahl der Stellen, die GARMIN_OUTPUT_DIR in der Prozess-Umgebung (os.environ) setzen: Zuweisung, setdefault, putenv,
    Wörterbuch direkt an apply_env (garmin_app_controller) oder os.environ.update."""
    n = 0
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if (isinstance(t, ast.Subscript) and isinstance(t.value, ast.Attribute) and t.value.attr == "environ"
                        and isinstance(t.slice, ast.Constant) and t.slice.value == "GARMIN_OUTPUT_DIR"):
                    n += 1
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args \
                and isinstance(node.args[0], ast.Constant) and node.args[0].value == "GARMIN_OUTPUT_DIR" \
                and ((node.func.attr == "setdefault" and isinstance(node.func.value, ast.Attribute) and node.func.value.attr == "environ")
                     or node.func.attr == "putenv"):
            n += 1
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Dict) \
                and any(isinstance(k, ast.Constant) and k.value == "GARMIN_OUTPUT_DIR" for k in node.args[0].keys):
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
            if name == "apply_env" or (name == "update" and isinstance(fn.value, ast.Attribute) and fn.value.attr == "environ"):
                n += 1
    return n


check("7i der Finder zählt Zuweisung, setdefault und putenv und lässt Lesen, Kindprozess-Wörterbücher und fremde Namen in Ruhe",
      _env_writes('import os\nos.environ["GARMIN_OUTPUT_DIR"] = x\n') == 1
      and _env_writes('import os\nos.environ.setdefault("GARMIN_OUTPUT_DIR", x)\n') == 1
      and _env_writes('import os\nos.putenv("GARMIN_OUTPUT_DIR", x)\n') == 1
      and _env_writes('env = {}\nenv["GARMIN_OUTPUT_DIR"] = x\n') == 0
      and _env_writes('import os\ny = os.environ["GARMIN_OUTPUT_DIR"]\nz = os.environ.get("GARMIN_OUTPUT_DIR")\n') == 0
      and _env_writes('import os\nos.environ["GARMIN_EMAIL"] = x\n') == 0)
check("7i der Finder zählt auch ein Wörterbuch, das direkt an apply_env oder os.environ.update geht",
      _env_writes('_controller.apply_env({"GARMIN_OUTPUT_DIR": x})\n') == 1
      and _env_writes('apply_env({"GARMIN_OUTPUT_DIR": x})\n') == 1
      and _env_writes('import os\nos.environ.update({"GARMIN_OUTPUT_DIR": x})\n') == 1
      and _env_writes('env.update({"GARMIN_OUTPUT_DIR": x})\n') == 0
      and _env_writes('_controller.apply_env({"GARMIN_EMAIL": x})\n') == 0)
_env_found, _env_scanned = {}, 0
for _p in sorted(_ROOT.rglob("*.py")):
    _rp = _p.relative_to(_ROOT).parts
    if _rp[0] in _ATOMIC_SKIP_TOP or any(part == "__pycache__" or part.startswith(".") for part in _rp):
        continue
    _env_scanned += 1
    _n = _env_writes(_p.read_text(encoding="utf-8"))
    if _n:
        _env_found["/".join(_rp)] = _n
check("7i die Wächter-Suche hat die Produktivdateien wirklich gelesen (nicht ins Leere)", _env_scanned > 50)
check("7i GARMIN_OUTPUT_DIR wird in-process genau an den bekannten Stellen gesetzt (13 in app/, dazu daily_update, mcp_server und der Helfer); "
      "eine weitere Stelle: stattdessen app/archive_env.apply_base_dir benutzen", _env_found == _ENV_WRITERS_EXPECTED)
if _env_found != _ENV_WRITERS_EXPECTED:
    print(f"    gefunden: {sorted(_env_found.items())}")

_ae_tree = ast.parse((_ROOT / "app/archive_env.py").read_text(encoding="utf-8"))
check("7i archive_env.py hat keine Importe auf Modulebene (nur lazy)",
      not [_n for _n in _ae_tree.body if isinstance(_n, (ast.Import, ast.ImportFrom))])
_ae_imports = sorted(_a.name for _n in ast.walk(_ae_tree) if isinstance(_n, ast.Import) for _a in _n.names)
check("7i archive_env.py importiert nur importlib, os und garmin_config: " + ", ".join(_ae_imports),
      _ae_imports == ["garmin_config", "importlib", "os"])
_ae_names = ({_n.id for _n in ast.walk(_ae_tree) if isinstance(_n, ast.Name)}
             | {_n.attr for _n in ast.walk(_ae_tree) if isinstance(_n, ast.Attribute)})
check("7i archive_env.py nennt kein print, open, logging, Path, mkdir, makedirs, write_text oder write_bytes: "
      + ", ".join(sorted(_ae_names & {"print", "open", "logging", "log", "Path", "mkdir", "makedirs", "write_text", "write_bytes"})),
      not (_ae_names & {"print", "open", "logging", "log", "Path", "mkdir", "makedirs", "write_text", "write_bytes"}))
check("7i Manifest: der Marker von archive_env steht im Manifest und im Code",
      "def apply_base_dir" in build_manifest.SCRIPT_SIGNATURES_BASE.get("app/archive_env.py", [])
      and "def apply_base_dir" in (_ROOT / "app/archive_env.py").read_text(encoding="utf-8"))


# -- 7j. conftest.py: die Home-Umleitung steht vor jedem Import der App (Test-Home) -------------------------------------
section("7j. tests/conftest.py leitet USERPROFILE und HOME auf einen Temp-Ordner um, bevor etwas von der App importiert wird")
# Ohne die Umleitung liest ein in einem Test gebautes Fenster die echte Einstellungsdatei (base_dir = das echte Archiv),
# schreibt index.html dorthin und überschreibt ~/.garmin_gui_lock. SETTINGS_FILE und PRESETS_FILE entstehen beim Import.
_cf_tree = ast.parse((_ROOT / "tests/conftest.py").read_text(encoding="utf-8"))
_CF_ALLOWED_BEFORE = {"atexit", "os", "shutil", "sys", "tempfile", "pathlib", "pytest"}


def _cf_env_index(tree, name):
    """Index der Modulebenen-Zuweisung os.environ["<name>"] = ... oder -1."""
    for i, node in enumerate(tree.body):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if (isinstance(t, ast.Subscript) and isinstance(t.value, ast.Attribute) and t.value.attr == "environ"
                        and isinstance(t.slice, ast.Constant) and t.slice.value == name):
                    return i
    return -1


def _cf_first_foreign_import(tree):
    """Index der ersten Modulebenen-Import-Anweisung eines Moduls außerhalb der erlaubten Liste oder -1."""
    for i, node in enumerate(tree.body):
        mods = []
        if isinstance(node, ast.Import):
            mods = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods = [(node.module or "").split(".")[0]]
        if any(m not in _CF_ALLOWED_BEFORE for m in mods):
            return i
    return -1


_cf_user, _cf_home = _cf_env_index(_cf_tree, "USERPROFILE"), _cf_env_index(_cf_tree, "HOME")
_cf_foreign = _cf_first_foreign_import(_cf_tree)
_cf_atexit = [i for i, n in enumerate(_cf_tree.body) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
              and isinstance(n.value.func, ast.Attribute) and n.value.func.attr == "register"
              and isinstance(n.value.func.value, ast.Name) and n.value.func.value.id == "atexit"]
check("7j der Finder erkennt die Zuweisungen und den ersten fremden Import (Muster-Quelle)",
      _cf_env_index(ast.parse('import os\nos.environ["USERPROFILE"] = x\n'), "USERPROFILE") == 1
      and _cf_env_index(ast.parse('import os\nx = 1\n'), "USERPROFILE") == -1
      and _cf_first_foreign_import(ast.parse("import os\nimport garmin_app_base\n")) == 1
      and _cf_first_foreign_import(ast.parse("import os\nfrom pathlib import Path\nimport pytest\n")) == -1)
check("7j conftest.py setzt USERPROFILE und HOME auf Modulebene", _cf_user >= 0 and _cf_home >= 0)
check("7j beide Zuweisungen stehen vor dem ersten Import eines anderen Moduls als atexit, os, shutil, sys, tempfile, pathlib, pytest",
      _cf_foreign == -1 or (_cf_user >= 0 and _cf_home >= 0 and max(_cf_user, _cf_home) < _cf_foreign))
check("7j der Ordner wird mit tempfile.mkdtemp(prefix=\"gla_home_\") angelegt und beim Programmende gelöscht (atexit.register)",
      "mkdtemp(prefix=\"gla_home_\")" in (_ROOT / "tests/conftest.py").read_text(encoding="utf-8") and len(_cf_atexit) == 1
      and _cf_atexit[0] > max(_cf_user, _cf_home))
check("7j test_home_isolated.py steht in run_tests.ps1 (pytest, nicht auskommentiert)",
      any(ln.lstrip().startswith("Run-And-Tee") and "test_home_isolated.py" in ln
          for ln in (_ROOT / "run_tests.ps1").read_text(encoding="utf-8").splitlines()))


# ══════════════════════════════════════════════════════════════════════════════
#  8. (reserved) mypy — type checking
# ══════════════════════════════════════════════════════════════════════════════
# section("8. mypy — type checking")
# Uncomment and implement when mypy is added to the toolchain.

# ── 7q (v1.7.9.8, P7.3): the B suite list of run_tests.ps1 ────────────────────
import re  # noqa: E402

_rt = (_ROOT / "run_tests.ps1").read_text(encoding="utf-8")
_b_block = re.search(r"^\$BSuites = @\((.*?)\)", _rt, re.M | re.S)
_b_suites = re.findall(r'"(test_\w+\.py)"', _b_block.group(1)) if _b_block else []
_b_expected = {p.name for p in (_ROOT / "tests").glob("test_personal_*.py")} | {
    "test_session_log.py", "test_key_status.py", "test_key_mask.py", "test_key_mask_wiring.py",
    "test_force_refetch_personal.py", "test_backup_personal.py", "test_density.py", "test_updater.py",
    "test_health_summary.py"}
check("7q run_tests.ps1 -Variant B: exactly every test_personal_*.py and the other B suites, each once "
      f"(missing {sorted(_b_expected - set(_b_suites))}, extra {sorted(set(_b_suites) - _b_expected)})",
      sorted(_b_suites) == sorted(_b_expected))
_run_labels = re.findall(r'^Run-And-Tee\s+"(?:python|pytest)"\s+@\([^)]*\)\s+"([^"]+)"', _rt, re.M)
check("7q every B suite has its Run-And-Tee line (else it would be skipped without a word)",
      set(_b_suites) <= set(_run_labels))

# ── 7s (v1.7.9.9.1, S13, S14): the CVE report and the three GitHub report runs do not hide a failure ─────────────────
section("7s. CVE-Prüfer und GitHub-Prüfläufe: Paketnamen ohne Groß-/Kleinschreibung, kein verschluckter Fehler")
import contextlib  # noqa: E402
import io  # noqa: E402

import check_cve_whitelist as _cve  # noqa: E402
import cve_whitelist as _cve_list  # noqa: E402

# pip-audit reports the normalized name (PEP 503: lower case, runs of - _ . are one "-"), the whitelist has the name of PyPI
_cve_missed = [n for n in _cve_list.CVE_WHITELIST
               if any(_cve.whitelist_entry(v) is not _cve_list.CVE_WHITELIST[n]
                      for v in (n, n.lower(), n.upper(), re.sub(r"[-_.]+", "-", n).lower(), n.replace("-", "_")))
               ] if hasattr(_cve, "whitelist_entry") else ["whitelist_entry is missing"]
check(f"7s every whitelist package is found under each spelling of its name (missed {_cve_missed})", _cve_missed == [])
check("7s a finding for \"pyjwt\" is not called not_relevant (the whitelist says PyJWT)",
      _cve.classify_finding("pyjwt", "some text")[0] == "unsure")
check("7s a package outside the whitelist stays not_relevant", _cve.classify_finding("py-jwt-other", "x") == ("not_relevant", ""))


def _cve_main(args, deps):
    """main() with a replaced pip-audit run -> (exit code, printed text)."""
    old_run, old_argv, out = _cve.run_pip_audit, sys.argv, io.StringIO()
    _cve.run_pip_audit, sys.argv = (lambda: deps), ["check_cve_whitelist.py", *args]
    try:
        with contextlib.redirect_stdout(out):
            return _cve.main(), out.getvalue()
    finally:
        _cve.run_pip_audit, sys.argv = old_run, old_argv


_cve_hit = [{"name": "pyjwt", "version": "0", "vulns": [{"id": "TEST-1", "description": "x", "fix_versions": []}]}]
check("7s no result of pip-audit: exit 0 in the local build, exit 1 with --strict",
      _cve_main([], None)[0] == 0 and _cve_main(["--full", "--strict"], None)[0] == 1)
check("7s without a result the text fits the exit code: \"not affected\" only in the local build, \"fails this run\" with --strict",
      "build is not affected" in _cve_main([], None)[1] and "fails this run" not in _cve_main([], None)[1]
      and "fails this run" in _cve_main(["--strict"], None)[1] and "not affected" not in _cve_main(["--strict"], None)[1])
check("7s findings never fail the run, also not with --strict",
      _cve_main([], _cve_hit)[0] == 0 and _cve_main(["--strict"], _cve_hit)[0] == 0
      and "1 total findings" in _cve_main(["--strict"], _cve_hit)[1])
check("7s no dependencies at all (an empty list) is no result: exit 1 with --strict, no \"No known vulnerabilities\"",
      _cve_main(["--strict"], [])[0] == 1 and "No known vulnerabilities" not in _cve_main([], [])[1])

_wf_dir = _ROOT.parent / ".github" / "workflows"
if _wf_dir.is_dir():
    _wf = {p.name: p.read_text(encoding="utf-8") for p in _wf_dir.glob("*.yml")}
    _wf_code = {n: "\n".join(ln for ln in t.splitlines() if not ln.lstrip().startswith("#")) for n, t in _wf.items()}
    _wf_bad = sorted(n for n, t in _wf_code.items() if re.search(r"\|\|\s*(true|:)|continue-on-error", t))
    check(f"7s no workflow swallows a failed step (|| true, continue-on-error; found in {_wf_bad})", _wf and _wf_bad == [])
    _wf_step = re.search(r"- name: Run CVE relevance report\n(.*?)(?=\n\s*- name:|\Z)", _wf_code.get("cve-check.yml", ""), re.S)
    _wf_step = _wf_step.group(1) if _wf_step else ""
    check("7s cve-check.yml runs the report with --strict, and shell: bash (pipefail) keeps its exit code behind the pipe",
          "check_cve_whitelist.py --full --strict | tee" in _wf_step and re.search(r"^\s*shell: bash$", _wf_step, re.M) is not None)
else:
    print("  –  7s workflow checks skipped (no .github folder next to src/)")


section("7t. GitHub-Workflows: Actions per Commit-SHA, Schreibrecht nur im Veröffentlichungs-Job")
if _wf_dir.is_dir():
    # A tag like @v4 can be moved to other code later, a commit cannot
    _wf_uses = [(n, u) for n, t in _wf_code.items() for u in re.findall(r"^\s*(?:- )?uses:\s*(.+?)\s*$", t, re.M)]
    _wf_loose = sorted(f"{n}: {u}" for n, u in _wf_uses
                       if not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)+@[0-9a-f]{40} # v\d+\.\d+\.\d+", u))
    check(f"7t every action is pinned to a commit, with its version as a comment (not pinned {_wf_loose})",
          len(_wf_uses) >= 20 and _wf_loose == [])
    _wf_pins = {}
    for _n, _u in _wf_uses:
        _wf_pins.setdefault("/".join(_u.split("@")[0].split("/")[:2]), set()).add(_u.split("@")[-1])
    check("7t the same action has the same commit in every workflow", all(len(v) == 1 for v in _wf_pins.values()))

    _wf_rel = _wf_code.get("build-release.yml", "")
    _wf_head, _, _wf_jobs = _wf_rel.partition("\njobs:\n")
    _wf_job = dict(re.findall(r"^  ([\w-]+):\n(.*?)(?=^  [\w-]+:\n|\Z)", _wf_jobs, re.M | re.S))
    _wf_b, _wf_p = _wf_job.get("build", ""), _wf_job.get("publish", "")
    # an "if: always()" on the job would start it after a failed build too
    check("7t build-release.yml has the two jobs build and publish, publish runs only after a successful build",
          sorted(_wf_job) == ["build", "publish"] and re.search(r"^    needs: build$", _wf_p, re.M) is not None
          and re.search(r"^    if:", _wf_p, re.M) is None)
    check("7t only the publish job may write: read-only for the workflow, no permissions of its own in build",
          re.findall(r"^permissions:\n((?:  .*\n?)+)", _wf_head, re.M) == ["  contents: read\n"]
          and "permissions:" not in _wf_b and re.findall(r"[\w-]+: write|write-all", _wf_rel) == ["contents: write"]
          and "    permissions:\n      contents: write\n" in _wf_p)
    check("7t the build gets no token: none in its steps, none left by the checkout",
          _wf_b != "" and not re.search(r"token|secrets", _wf_b, re.I)
          and not re.search(r"token|secrets|^env:", _wf_head, re.I | re.M)
          and _wf_rel.count("actions/checkout@") == _wf_rel.count("persist-credentials: false") == 2)
    _wf_req = re.search(r"^requests.*$", (_ROOT.parent / "requirements.txt").read_text(encoding="utf-8"), re.M).group(0).strip()
    check("7t publish installs requests only (range as in requirements.txt), never the project packages, and does not build",
          re.findall(r"pip install (.*)", _wf_p) == [f'"{_wf_req}"'] and "github.py build" not in _wf_p
          and "github.py build" in _wf_b and "github.py publish" not in _wf_b)
    # The files of the build are data: next to the checkout they could replace the script that runs with the write right
    check("7t publish loads the files into a folder outside the checkout and publishes from there",
          re.search(r"name: release-files\n\s+path: \$\{\{ runner\.temp \}\}/release-files$", _wf_p, re.M) is not None
          and 'publish "$env:RUNNER_TEMP/release-files"' in _wf_p)
    _wf_up = re.search(r"name: release-files\n\s+path: \|\n((?:\s+src/.*\n)+)", _wf_b)
    from build_venv import names_for as _wf_names  # noqa: E402
    check("7t build hands over exactly the 8 release files, and none may be missing",
          _wf_up is not None and "if-no-files-found: error" in _wf_b
          and sorted(ln.strip() for ln in _wf_up.group(1).splitlines())
          == sorted("src/" + _wf_names(v)[f"{t}_{k}"] for v in "AB" for t in ("t2", "t3") for k in ("zip", "checksum")))
else:
    print("  –  7t workflow checks skipped (no .github folder next to src/)")

# ── Summary ────────────────────────────────────────────────────────────────────
summary()
