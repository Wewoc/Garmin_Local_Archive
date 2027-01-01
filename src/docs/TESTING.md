# Garmin Local Archive — Testing

The test suites (one list in `run_tests.ps1`, counts in [METRICS.md](METRICS.md)) cover the full pipeline — no network, no API required
(the Chat tab's Cloud LLM/MCP-tool-calling tests mock every SDK/HTTP call,
same as everything else here):

```bash
python tests/test_local.py                    # Garmin pipeline — cross-module checks (determinism, invariants, robustness, end-to-end)
python tests/test_<module>.py                 # Garmin pipeline — mostly one file per module of src/garmin/ (e.g. test_writer.py, test_quality.py, test_collector.py; shared setup in tests/gla_testenv.py)
python tests/test_prop_*.py  tests/test_fuzz_parsers.py   # Property tests and parser fuzzing with generated inputs (hypothesis)
python tests/test_personal_<part>.py            # Personal API (variant B) — see run_tests.ps1 for the full list
python tests/test_local_context.py            # Context pipeline (external APIs mocked)
python tests/test_diary.py                    # Diary — model, writer, reader, history, search, backup, restore (no Qt)
pytest tests/test_diary_panel.py              # Diary tab and its dialogs
python tests/test_dashboard.py                # Dashboard pipeline
python tests/test_broker.py                   # Broker layer (health_map / gateway_map routing, metadata_map)
python tests/test_mcp.py                      # MCP layer (mcp_map protocol translation)
python tests/test_mcp_sync_lock.py            # Lock between cache syncs of two processes
python tests/test_mcp_stdio.py                # MCP server with --stdio
python tests/test_export.py                   # Export Layer
python tests/test_app_logic.py                # App layer (entry points, path resolution)
python tests/test_daily_update.py             # Daily update (schema check, unattended migration with its safety copy, settings reach the run)
pytest tests/test_qt_app.py                   # PyQt6 App layer
python tests/test_static.py                   # ruff + bandit + regression guards
python tests/test_build_output.py             # Build output validation (run after build)
pytest tests/test_gaps_*.py                   # Rules found unchecked by the mutation round (archive data, access, release files)
pytest tests/test_cloud_llm.py                # Chat tab — Cloud LLM connector
pytest tests/test_mcp_tool_chat.py            # Chat tab — Ollama + MCP tool-calling
pytest tests/test_magnitude_client.py         # Chat tab — Magnitude connector
pytest tests/test_cloud_tool_chat.py          # Chat tab — Cloud + MCP tool-calling, streaming
pytest tests/test_chat_session_store.py       # Chat tab — session save/load/resume
pytest tests/test_cloud_credential_store.py   # Chat tab — API key storage in Windows Credential Manager
pytest tests/test_mcp_process.py              # MCP Server Start/Stop process control
pytest tests/test_health_summary.py           # Health Summary PDF: numbers, PDF, dialog
python tests/test_updater.py                  # T2 + T3 self-updater
```

`build_all.py` runs `run_tests.ps1` — all suites, one list, the pytest ones included — as the pre-build gate; a failing suite aborts the build before either target is built. `test_build_output.py` and `test_app_logic.py` run automatically after both builds complete, as post-build gates. `test_qt_app.py` and the Chat-tab/MCP-process suites are part of that list and can still be run on their own via `pytest`.

GUI changes are verified manually before release. Automated builds and release packaging run via a manually-triggered GitHub Actions workflow (`build-release.yml`) — not on every push, kept as a deliberate one-click step so not every commit cuts a release. The build job has read access only; a second job publishes the finished files (v1.7.9.9.1).
