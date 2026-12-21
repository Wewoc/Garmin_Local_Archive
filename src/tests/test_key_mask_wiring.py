# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
tests/test_key_mask_wiring.py
Garmin Local Archive — the key mask in the settings panel (v1.7.9.7, block P6d-2b)

Tests app/key_mask_wiring.py (the real functions handed to the mask) and the variant switch in app/panel_settings.py:
variant A stays as it is, variant B hides the Garmin account and shows the key mask. Every key store, API and folder
function is a stand-in; the real Credential Manager, the network and the real data folder are never reached. The marker
plays the key.

Run from the project folder:
    python -m pytest tests/test_key_mask_wiring.py -v
"""

import sys
import threading
from datetime import date
from unittest.mock import MagicMock, patch

from PyQt6.QtWidgets import QLabel, QLineEdit, QMessageBox

MARKER = "MARKER-KEY-5c21e0aa-not-a-real-key"
FOLDER = "D:/test/archive"
API_TEXT = "Garmin rejected the Personal API key (HTTP 401); check or recreate the key"


def _app(settings=None):
    """A minimal app stub: settings, colours, the Main-Thread dispatch and the thread-safe log of the real app."""
    app = MagicMock()
    app.BG, app.BG2, app.BG3 = "#12101f", "#1a1729", "#231f38"
    app.ACCENT, app.ACCENT2 = "#a259f7", "#6e3fcf"
    app.TEXT, app.TEXT2, app.YELLOW = "#eaeaea", "#a0a0b0", "#f5a623"
    app.settings = dict({"base_dir": FOLDER} if settings is None else settings)
    app._is_running.return_value = False
    app._ctx_running = False
    app.pending = []
    app._dispatch = lambda fn, *a: app.pending.append(lambda: fn(*a))
    app.logged = []
    app._log_bg = lambda text: app.logged.append(text)
    app._log = lambda text: app.logged.append(text)
    return app


class Stores:
    """Stand-ins for the key module, the API module and the folder helper; patched in before a mask is built."""

    def __init__(self, monkeypatch):
        import garmin_personal_api as pa
        import garmin_personal_key as pk
        from app import archive_env

        self.applied, self.stored, self.cleared, self.tests = [], [], 0, 0
        self.key_info_result = (None, None)
        self.key_info_calls = 0
        self.test_result = (True, "fine")
        self.main_id = threading.get_ident()
        self.test_thread_id = None
        monkeypatch.setattr(archive_env, "apply_base_dir", lambda text: self.applied.append(text))
        monkeypatch.setattr(pk, "store_key", self._store_key)
        monkeypatch.setattr(pk, "clear_key", self._clear_key)
        monkeypatch.setattr(pk, "key_info", self._key_info)
        monkeypatch.setattr(pa, "test_connection", self._test_connection)

    def _store_key(self, key, expires):
        self.stored.append((key, expires))
        self.key_info_result = ({"expires": expires}, None)
        return True

    def _clear_key(self):
        self.cleared += 1
        self.key_info_result = (None, None)
        return True

    def _key_info(self):
        self.key_info_calls += 1
        return self.key_info_result

    def _test_connection(self):
        self.tests += 1
        self.test_thread_id = threading.get_ident()
        return self.test_result


def _mask(qtbot, app):
    from app.key_mask_wiring import make_key_mask

    mask = make_key_mask(app)
    qtbot.addWidget(mask)
    return mask


def _finish(mask, app):
    mask._thread.join(10)
    assert not mask._thread.is_alive()
    while app.pending:
        app.pending.pop(0)()


def _panel(qtbot, app):
    with patch("garmin_app_settings.load_password", return_value=""):
        from app.panel_settings import PanelSettings

        panel = PanelSettings(app)
        qtbot.addWidget(panel)
    return panel


def _variant(monkeypatch, value):
    import build_variant

    monkeypatch.setattr(build_variant, "BUILD_VARIANT", value)


def _labels(panel):
    return {lab.text(): lab for lab in panel.findChildren(QLabel)}


# ── 1. the wiring ───────────────────────────────────────────────────────────────────────────────

def test_the_saved_folder_of_the_settings_is_applied(qtbot, monkeypatch):
    stores = Stores(monkeypatch)
    _mask(qtbot, _app())
    assert stores.applied == [FOLDER]


def test_no_folder_in_the_settings_means_no_key_action(qtbot, monkeypatch):
    from app.key_mask import _TXT_NO_FOLDER

    stores = Stores(monkeypatch)
    mask = _mask(qtbot, _app(settings={}))
    assert stores.applied == [] and stores.key_info_calls == 0
    assert mask._status.text() == _TXT_NO_FOLDER


def test_save_reaches_the_store_function_with_the_typed_key(qtbot, monkeypatch):
    from app.key_mask import _TXT_SAVED

    stores = Stores(monkeypatch)
    mask = _mask(qtbot, _app())
    mask._key.insert(MARKER)
    mask._on_save()
    assert len(stores.stored) == 1 and stores.stored[0][0] == MARKER and isinstance(stores.stored[0][1], date)
    assert mask._msg.text() == _TXT_SAVED
    assert mask._key.text() == ""


def test_remove_asks_and_reaches_clear_key(qtbot, monkeypatch):
    from app.key_mask import _TXT_REMOVED

    stores = Stores(monkeypatch)
    stores.key_info_result = ({"expires": date(2099, 1, 1)}, None)
    asked = []

    def _question(parent, title, text, buttons, default):
        asked.append((text, default))
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", staticmethod(_question))
    mask = _mask(qtbot, _app())
    mask._on_remove()
    assert stores.cleared == 1 and len(asked) == 1
    assert mask._msg.text() == _TXT_REMOVED


def test_the_question_box_answers_no_by_default_and_by_closing(qtbot, monkeypatch):
    stores = Stores(monkeypatch)
    seen = []

    def _question(parent, title, text, buttons, default):
        seen.append((buttons, default))
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", staticmethod(_question))
    mask = _mask(qtbot, _app())
    assert mask._confirm("remove?") is False
    yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
    assert seen == [(yes | no, no)]
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a: QMessageBox.StandardButton.Yes))
    assert mask._confirm("remove?") is True
    assert stores.cleared == 0


def test_the_connection_test_logs_the_fixed_text_and_hands_the_answer_on(qtbot, monkeypatch):
    stores = Stores(monkeypatch)
    stores.key_info_result = ({"expires": date(2099, 1, 1)}, None)
    stores.test_result = (False, API_TEXT)
    app = _app()
    mask = _mask(qtbot, app)
    mask._on_test()
    _finish(mask, app)
    assert stores.tests == 1 and stores.test_thread_id != stores.main_id
    assert app.logged == ["Personal API connection test: " + API_TEXT]
    assert mask._msg.text() == API_TEXT
    assert not any(MARKER in line for line in app.logged)


def test_a_failed_test_is_shown_as_a_warning_and_a_good_one_is_not(qtbot, monkeypatch):
    stores = Stores(monkeypatch)
    stores.key_info_result = ({"expires": date(2099, 1, 1)}, None)
    app = _app()
    mask = _mask(qtbot, app)
    stores.test_result = (False, API_TEXT)
    mask._on_test()
    _finish(mask, app)
    assert app.YELLOW in mask._msg.styleSheet()
    stores.test_result = (True, "fine")
    mask._on_test()
    _finish(mask, app)
    assert app.TEXT in mask._msg.styleSheet() and app.YELLOW not in mask._msg.styleSheet()


def test_an_unusable_test_answer_is_not_logged(qtbot, monkeypatch):
    stores = Stores(monkeypatch)
    stores.key_info_result = ({"expires": date(2099, 1, 1)}, None)
    stores.test_result = (True, None)
    app = _app()
    mask = _mask(qtbot, app)
    mask._on_test()
    _finish(mask, app)
    assert app.logged == []


def test_the_mask_reports_back_through_the_dispatch_of_the_app(qtbot, monkeypatch):
    stores = Stores(monkeypatch)
    stores.key_info_result = ({"expires": date(2099, 1, 1)}, None)
    app = _app()
    mask = _mask(qtbot, app)
    mask._on_test()
    mask._thread.join(10)
    assert len(app.pending) == 1                              # the answer waits for the Main Thread: it went through app._dispatch
    assert mask._msg.text() != "fine"
    while app.pending:
        app.pending.pop(0)()
    assert mask._msg.text() == "fine"


def test_the_colours_of_the_app_are_used(qtbot, monkeypatch):
    stores = Stores(monkeypatch)
    app = _app()
    mask = _mask(qtbot, app)                                  # no key: not a warning
    assert app.TEXT in mask._status.styleSheet()
    stores.key_info_result = ({"expires": date(2000, 1, 1)}, None)
    mask.refresh()                                            # expired: a warning
    assert app.YELLOW in mask._status.styleSheet()


# ── 1b. busy: a run or a context sync is under way (K5) ────────────────────────────────────────

def test_the_mask_is_busy_while_a_run_or_a_context_sync_is_under_way(qtbot, monkeypatch):
    from app.key_mask import _TXT_BUSY

    for running, ctx in ((True, False), (False, True), (True, True)):
        stores = Stores(monkeypatch)
        app = _app()
        mask = _mask(qtbot, app)                              # built while nothing runs
        app._is_running.return_value, app._ctx_running = running, ctx
        mask._key.insert(MARKER)
        mask._on_save()
        mask._on_remove()
        mask._on_test()
        assert stores.applied == [FOLDER]                     # only the build applied the folder
        assert stores.stored == [] and stores.cleared == 0 and stores.tests == 0
        assert mask._msg.text() == _TXT_BUSY and mask._key.text() == MARKER


def test_the_mask_works_when_nothing_runs_and_reads_the_flags_at_every_action(qtbot, monkeypatch):
    from app.key_mask import _TXT_BUSY, _TXT_SAVED

    stores = Stores(monkeypatch)
    app = _app()
    mask = _mask(qtbot, app)
    app._ctx_running = True
    mask._key.insert(MARKER)
    mask._on_save()
    assert stores.stored == [] and mask._msg.text() == _TXT_BUSY
    app._ctx_running = False                                  # read at every action, not once at build
    mask._on_save()
    assert len(stores.stored) == 1 and mask._msg.text() == _TXT_SAVED
    assert stores.applied == [FOLDER, FOLDER]


def test_refresh_after_the_settings_are_saved_waits_while_a_run_is_under_way(qtbot, monkeypatch):
    from app.key_mask import _TXT_BUSY_REFRESH

    stores = Stores(monkeypatch)
    app = _app()
    mask = _mask(qtbot, app)
    reads = stores.key_info_calls
    app._is_running.return_value = True
    app.settings["base_dir"] = "D:/other"
    mask.refresh()
    assert stores.applied == [FOLDER] and stores.key_info_calls == reads
    assert mask._msg.text() == _TXT_BUSY_REFRESH
    app._is_running.return_value = False
    mask.refresh()
    assert stores.applied == [FOLDER, "D:/other"]


# ── 2. the settings panel in variant A ──────────────────────────────────────────────────────────

def test_variant_a_has_no_key_mask_and_shows_the_garmin_account(qtbot, monkeypatch):
    _variant(monkeypatch, "A")
    panel = _panel(qtbot, _app())
    assert panel._key_mask is None
    assert not panel._email.isHidden() and not panel._password.isHidden()
    labels = _labels(panel)
    assert "GARMIN ACCOUNT" in labels and not labels["GARMIN ACCOUNT"].isHidden()
    assert "PERSONAL API KEY" not in labels


def test_variant_a_does_not_load_the_wiring_module(qtbot, monkeypatch):
    _variant(monkeypatch, "A")
    monkeypatch.delitem(sys.modules, "app.key_mask_wiring", raising=False)
    _panel(qtbot, _app())
    assert "app.key_mask_wiring" not in sys.modules


def test_an_unknown_variant_counts_as_a_here_and_does_not_crash(qtbot, monkeypatch):
    _variant(monkeypatch, "X")
    panel = _panel(qtbot, _app())
    assert panel._key_mask is None and not panel._email.isHidden()


def test_variant_a_save_does_not_touch_a_mask(qtbot, monkeypatch):
    _variant(monkeypatch, "A")
    panel = _panel(qtbot, _app())
    with patch.object(panel, "_safe_save"), patch("app.panel_settings.save_password"):
        panel._save()                                          # must not raise: there is no mask to refresh


# ── 3. the settings panel in variant B ──────────────────────────────────────────────────────────

def test_variant_b_shows_the_mask_in_its_own_section(qtbot, monkeypatch):
    from app.key_mask import KeyMask

    _variant(monkeypatch, "B")
    Stores(monkeypatch)
    panel = _panel(qtbot, _app())
    assert isinstance(panel._key_mask, KeyMask) and panel.isAncestorOf(panel._key_mask)
    labels = _labels(panel)
    assert "PERSONAL API KEY" in labels and not labels["PERSONAL API KEY"].isHidden()
    assert any("data folder saved in Settings" in text for text in labels)


def test_variant_b_hides_the_garmin_account_but_keeps_its_widgets(qtbot, monkeypatch):
    _variant(monkeypatch, "B")
    Stores(monkeypatch)
    panel = _panel(qtbot, _app())
    labels = _labels(panel)
    assert labels["GARMIN ACCOUNT"].isHidden()
    assert labels["Email"].isHidden() and labels["Password"].isHidden()
    assert panel._email.isHidden() and panel._password.isHidden()
    panel._email.setText("a@b.c")
    panel._password.setText("pw")
    s = panel._collect_settings()
    assert s["email"] == "a@b.c" and s["password"] == "pw"     # collected and saved as before (A5)


def test_variant_b_changes_no_other_part_of_the_panel(qtbot, monkeypatch):
    _variant(monkeypatch, "A")
    keys_a = set(_panel(qtbot, _app())._collect_settings())
    labels_a = set(_labels(_panel(qtbot, _app())))
    _variant(monkeypatch, "B")
    Stores(monkeypatch)
    panel_b = _panel(qtbot, _app())
    assert set(panel_b._collect_settings()) == keys_a           # no new key, none removed
    new = set(_labels(panel_b)) - labels_a
    assert "PERSONAL API KEY" in new


def test_the_mask_is_built_once_and_reads_the_key_state_once(qtbot, monkeypatch):
    _variant(monkeypatch, "B")
    stores = Stores(monkeypatch)
    _panel(qtbot, _app())
    assert stores.applied == [FOLDER] and stores.key_info_calls == 1


def test_variant_b_without_a_folder_makes_no_key_store_call(qtbot, monkeypatch):
    _variant(monkeypatch, "B")
    stores = Stores(monkeypatch)
    _panel(qtbot, _app(settings={}))
    assert stores.applied == [] and stores.key_info_calls == 0


def test_the_mask_follows_the_saved_folder_not_the_text_field(qtbot, monkeypatch):
    _variant(monkeypatch, "B")
    stores = Stores(monkeypatch)
    app = _app()
    panel = _panel(qtbot, app)
    panel._base_dir.setText("D:/typed/but/not/saved")
    panel._key_mask.refresh()
    assert stores.applied[-1] == FOLDER                         # the settings as saved, not what is typed
    with patch.object(panel, "_safe_save"), patch("app.panel_settings.save_password"):
        panel._save()
    assert stores.applied[-1] == "D:/typed/but/not/saved"       # after the save the new folder counts


def test_save_settings_refreshes_the_mask(qtbot, monkeypatch):
    _variant(monkeypatch, "B")
    Stores(monkeypatch)
    panel = _panel(qtbot, _app())
    with patch.object(panel, "_safe_save"), patch("app.panel_settings.save_password"), \
            patch.object(panel._key_mask, "refresh") as refresh:
        panel._save()
    refresh.assert_called_once_with()


def test_the_key_never_reaches_the_settings_or_another_field(qtbot, monkeypatch):
    _variant(monkeypatch, "B")
    stores = Stores(monkeypatch)
    app = _app()
    panel = _panel(qtbot, app)
    panel._key_mask._key.insert(MARKER)
    panel._key_mask._on_save()
    assert stores.stored[0][0] == MARKER                        # the one place it went
    with patch.object(panel, "_safe_save") as safe, patch("app.panel_settings.save_password") as save_pw:
        panel._save()
    assert MARKER not in repr(app.settings) and MARKER not in repr(safe.call_args) and MARKER not in repr(save_pw.call_args)
    assert not any(MARKER in line.text() for line in panel.findChildren(QLineEdit))
    assert not any(MARKER in lab.text() or MARKER in lab.toolTip() for lab in panel.findChildren(QLabel))
    assert not any(MARKER in line for line in app.logged)


def test_variant_b_says_that_some_metrics_are_missing_and_names_none(qtbot, monkeypatch):
    _variant(monkeypatch, "B")
    Stores(monkeypatch)
    panel = _panel(qtbot, _app())
    labels = _labels(panel)
    found = [text for text in labels if text.startswith("Some metrics are not available in variant B")]
    assert len(found) == 1
    sentence = found[0]
    assert "README" in sentence and "What variant B does not deliver" in sentence
    for name in ("training", "readiness", "race", "stress", "respiration", "steps", "sleep", "series"):
        assert name not in sentence.lower()                    # no metric is named: the table in the README is the one place
    assert not labels[sentence].isHidden() and labels[sentence].wordWrap()


def test_variant_a_has_no_missing_metrics_sentence(qtbot, monkeypatch):
    _variant(monkeypatch, "A")
    panel = _panel(qtbot, _app())
    assert not any(text.startswith("Some metrics are not available") for text in _labels(panel))


def test_the_mask_is_styled_like_the_panel(qtbot, monkeypatch):
    _variant(monkeypatch, "B")
    Stores(monkeypatch)
    app = _app()
    panel = _panel(qtbot, app)
    style = panel._key_mask.styleSheet()
    assert app.BG3 in style and app.TEXT in style and "QPushButton" in style and "QLineEdit" in style
