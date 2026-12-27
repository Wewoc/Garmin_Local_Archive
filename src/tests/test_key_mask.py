# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
tests/test_key_mask.py
Garmin Local Archive — the key mask of variant B (v1.7.9.7, block P6d-2a)

Tests app/key_mask.py: the KeyMask widget with every action handed in as a function. All of them are stand-ins here:
no real key store, no Credential Manager, no network, no real data folder. The marker below plays the key; it must
never show up in a text of the widget, in the log or in the output, and the field must be empty after every attempt.

Run from the project folder:
    python -m pytest tests/test_key_mask.py -v
"""

import threading
from datetime import date, timedelta
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton, QWidget

MARKER = "MARKER-KEY-9f3a71c2-not-a-real-key"
TODAY = date(2026, 12, 17)
STATES = ("no_key", "stored", "expiring", "expired", "unreadable")


def _state(name, expires=None, days=None):
    return {
        "state": name,
        "expires": expires,
        "days_left": days,
        "text": f"[{name}] sentence",
        "warn": name in ("expiring", "expired", "unreadable"),
        "can_save": True,
        "can_test": name in ("stored", "expiring", "expired"),
        "can_remove": name != "no_key",
    }


class Env:
    """The stand-ins of one mask, with a record of every call."""

    def __init__(self, base_dir="D:/test/archive", state="no_key"):
        self.base_dir = base_dir
        self.state = _state(state)
        self.calls = []
        self.stored = []
        self.store_result = True
        self.store_error = None
        self.store_keeps = True
        self.clear_result = True
        self.clear_error = None
        self.clear_removes = True
        self.apply_error = None
        self.base_error = None
        self.describe_error = None
        self.test_result = (True, "fine")
        self.test_error = None
        self.gate = None
        self.confirm_answer = True
        self.confirm_error = None
        self.confirm_texts = []
        self.pending = []
        self.main_id = threading.get_ident()
        self.apply_ids = []
        self.test_ids = []
        self.test_daemon = []
        self.mask = None
        self.field_at_store = []
        self.busy = False
        self.busy_error = None
        self.busy_calls = 0

    def get_base_dir(self):
        self.calls.append("get_base_dir")
        if self.base_error is not None:
            raise self.base_error
        return self.base_dir

    def apply_base_dir(self, text):
        self.calls.append(("apply", text))
        self.apply_ids.append(threading.get_ident())
        if self.apply_error is not None:
            raise self.apply_error

    def describe(self):
        self.calls.append("describe")
        if self.describe_error is not None:
            raise self.describe_error
        return dict(self.state)

    def store_key(self, key, expires):
        self.calls.append("store_key")
        if self.mask is not None:
            self.field_at_store.append(self.mask._key.text())      # what the field holds while the key store works
        self.stored.append((key, expires))
        if self.store_error is not None:
            raise self.store_error
        if self.store_result is True and self.store_keeps:
            self.state = _state("stored", expires.isoformat(), 90)
        return self.store_result

    def clear_key(self):
        self.calls.append("clear_key")
        if self.clear_error is not None:
            raise self.clear_error
        if self.clear_result is True and self.clear_removes:
            self.state = _state("no_key")
        return self.clear_result

    def test_connection(self):
        self.calls.append("test_connection")
        self.test_ids.append(threading.get_ident())
        self.test_daemon.append(threading.current_thread().daemon)
        if self.gate is not None:
            assert self.gate.wait(10)
        if self.test_error is not None:
            raise self.test_error
        return self.test_result

    def dispatch(self, fn):
        self.pending.append(fn)

    def confirm(self, text):
        self.calls.append("confirm")
        self.confirm_texts.append(text)
        if self.confirm_error is not None:
            raise self.confirm_error
        return self.confirm_answer

    def is_busy(self):
        self.busy_calls += 1
        if self.busy_error is not None:
            raise self.busy_error
        return self.busy

    def run_pending(self):
        while self.pending:
            self.pending.pop(0)()

    def build(self, qtbot, register=True, **extra):
        from app.key_mask import KeyMask

        mask = KeyMask(None, get_base_dir=self.get_base_dir, apply_base_dir=self.apply_base_dir,
                       store_key=self.store_key, clear_key=self.clear_key, test_connection=self.test_connection,
                       dispatch=self.dispatch, confirm=self.confirm, describe=self.describe, today=TODAY, **extra)
        self.mask = mask
        if register:
            qtbot.addWidget(mask)
        return mask


def _all_texts(mask):
    """Every text a user (or a screenshot) could see in the mask, including tooltips and placeholders."""
    out = []
    for w in [mask] + mask.findChildren(QWidget):
        out.append(w.toolTip())
        if isinstance(w, (QLabel, QPushButton)):
            out.append(w.text())
        if isinstance(w, QLineEdit):
            out += [w.text(), w.placeholderText(), w.displayText()]
        if isinstance(w, QComboBox):
            out += [w.itemText(i) for i in range(w.count())] + [w.currentText()]
    return out


def _type(mask, text):
    """Type a key the way a user does (key clicks, so Qt records an undo history in a normal field)."""
    mask._key.clear()
    mask._key.insert(text)


def _finish_test(mask, env):
    mask._thread.join(10)
    assert not mask._thread.is_alive()
    env.run_pending()


# ── 1. build, states and buttons ────────────────────────────────────────────────────────────────

def test_link_to_the_key_page_sits_below_the_key_field(qtbot):
    mask = Env().build(qtbot)
    link, layout = mask._link, mask.layout()
    assert 'href="https://connect.garmin.com/app/settings/personalApiToken"' in link.text()
    assert link.openExternalLinks()
    assert layout.indexOf(link) == layout.indexOf(mask._key) + 1


def test_the_key_field_is_a_password_field(qtbot):
    from PyQt6.QtWidgets import QLineEdit as _LE

    mask = Env().build(qtbot)
    assert mask._key.echoMode() == _LE.EchoMode.Password


def test_the_clipboard_note_is_a_tooltip_only(qtbot):
    mask = Env().build(qtbot)
    assert "clipboard" in mask._key.toolTip()


def test_building_applies_the_folder_once_then_reads_the_state_once(qtbot):
    env = Env()
    env.build(qtbot)
    assert env.calls == ["get_base_dir", ("apply", "D:/test/archive"), "describe"]
    assert env.apply_ids == [env.main_id]


@pytest.mark.parametrize("name", STATES)
def test_status_and_buttons_follow_the_state(qtbot, name):
    env = Env(state=name)
    mask = env.build(qtbot)
    st = _state(name)
    assert mask._status.text() == st["text"]
    assert mask._save_btn.isEnabled() is True
    assert mask._test_btn.isEnabled() is st["can_test"]
    assert mask._remove_btn.isEnabled() is st["can_remove"]


def test_colours_are_applied_by_warning(qtbot):
    colors = {"text": "#111111", "warn": "#ff0000"}
    mask = Env(state="stored").build(qtbot, colors=colors)
    assert "#111111" in mask._status.styleSheet()
    env = Env(state="expired")
    mask = env.build(qtbot, colors=colors)
    assert "#ff0000" in mask._status.styleSheet()


def test_without_colours_nothing_is_painted(qtbot):
    mask = Env(state="expired").build(qtbot)
    assert mask._status.styleSheet() == ""


def test_the_date_field_shows_only_for_the_date_choice(qtbot):
    from app.key_mask import _TXT_CHOICE_DATE

    mask = Env().build(qtbot)
    assert mask._date.isHidden()
    mask._runtime.setCurrentText(_TXT_CHOICE_DATE)
    assert not mask._date.isHidden()
    mask._runtime.setCurrentIndex(0)
    assert mask._date.isHidden()


def test_the_default_describe_is_key_status_describe(qtbot, monkeypatch):
    import garmin_personal_key as pk
    from app import key_status
    from app.key_mask import KeyMask

    monkeypatch.setattr(pk, "key_info", lambda: (None, None))
    env = Env()
    mask = KeyMask(None, get_base_dir=env.get_base_dir, apply_base_dir=env.apply_base_dir, store_key=env.store_key,
                   clear_key=env.clear_key, test_connection=env.test_connection, dispatch=env.dispatch,
                   confirm=env.confirm, today=TODAY)
    qtbot.addWidget(mask)
    assert mask._status.text() == key_status.describe(TODAY)["text"] == "No Personal API key is stored."


def test_every_action_function_is_required(qtbot):
    from app.key_mask import KeyMask

    env = Env()
    full = dict(get_base_dir=env.get_base_dir, apply_base_dir=env.apply_base_dir, store_key=env.store_key,
                clear_key=env.clear_key, test_connection=env.test_connection, dispatch=env.dispatch, confirm=env.confirm,
                describe=env.describe)
    for name in ("get_base_dir", "apply_base_dir", "store_key", "clear_key", "test_connection", "dispatch", "confirm"):
        args = {k: v for k, v in full.items() if k != name}
        with pytest.raises(TypeError):
            KeyMask(None, **args)              # no default: a test can never reach the real key store by accident


def test_the_labels_do_not_read_rich_text(qtbot):
    from PyQt6.QtCore import Qt

    mask = Env().build(qtbot)
    assert mask._status.textFormat() == Qt.TextFormat.PlainText
    assert mask._msg.textFormat() == Qt.TextFormat.PlainText


def test_refresh_twice_gives_the_same_picture(qtbot):
    env = Env(state="expiring")
    mask = env.build(qtbot)
    first = (mask._status.text(), mask._save_btn.isEnabled(), mask._test_btn.isEnabled(), mask._remove_btn.isEnabled())
    mask.refresh()
    mask.refresh()
    assert first == (mask._status.text(), mask._save_btn.isEnabled(), mask._test_btn.isEnabled(), mask._remove_btn.isEnabled())


@pytest.mark.parametrize("answer", [{}, {"state": "x"}, {"text": 5, "state": "x"}, None, "text", ["a"]])
def test_an_unusable_describe_answer_is_shown_as_unreadable(qtbot, answer):
    from app.key_mask import _TXT_STATE_ERR

    env = Env()
    env.describe = lambda: answer
    mask = env.build(qtbot)
    assert mask._status.text() == _TXT_STATE_ERR


def test_a_describe_answer_without_flags_locks_the_buttons(qtbot):
    env = Env()
    env.describe = lambda: {"state": "weird", "text": "odd"}
    mask = env.build(qtbot)
    assert mask._status.text() == "odd"
    assert not (mask._save_btn.isEnabled() or mask._test_btn.isEnabled() or mask._remove_btn.isEnabled())


# ── 2. no usable data folder ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad", ["", "   ", None, 5, Path("D:/x")])
def test_no_folder_means_no_key_action(qtbot, bad):
    from app.key_mask import _TXT_NO_FOLDER

    env = Env(base_dir=bad, state="stored")
    mask = env.build(qtbot)
    assert env.calls == ["get_base_dir"]
    assert mask._status.text() == _TXT_NO_FOLDER
    assert not (mask._save_btn.isEnabled() or mask._test_btn.isEnabled() or mask._remove_btn.isEnabled())
    _type(mask, MARKER)
    mask._on_save()
    mask._on_test()
    mask._on_remove()
    assert env.calls.count("store_key") == env.calls.count("clear_key") == env.calls.count("test_connection") == 0
    assert "describe" not in env.calls and not any(isinstance(c, tuple) for c in env.calls)
    assert mask._msg.text() == _TXT_NO_FOLDER


def test_a_failing_folder_function_is_a_fixed_sentence_with_the_type_name(qtbot):
    env = Env()
    env.base_error = KeyError(MARKER)
    mask = env.build(qtbot)
    assert "KeyError" in mask._status.text() and MARKER not in mask._status.text()
    assert "describe" not in env.calls
    assert not mask._save_btn.isEnabled()


def test_a_failing_apply_locks_everything(qtbot):
    env = Env()
    env.apply_error = ValueError(MARKER)
    mask = env.build(qtbot)
    assert "ValueError" in mask._status.text() and MARKER not in mask._status.text()
    assert "describe" not in env.calls
    assert not (mask._save_btn.isEnabled() or mask._test_btn.isEnabled() or mask._remove_btn.isEnabled())


def test_a_failing_describe_is_shown_as_unreadable(qtbot):
    from app.key_mask import _TXT_STATE_ERR

    env = Env()
    env.describe_error = RuntimeError(MARKER)
    mask = env.build(qtbot)
    assert mask._status.text() == _TXT_STATE_ERR
    assert mask._save_btn.isEnabled() and mask._remove_btn.isEnabled() and not mask._test_btn.isEnabled()


# ── 3. save ─────────────────────────────────────────────────────────────────────────────────────

def test_save_hands_the_key_over_once_and_empties_the_field(qtbot):
    from app.key_mask import _TXT_SAVED

    env = Env()
    mask = env.build(qtbot)
    _type(mask, MARKER)
    assert mask._key.isUndoAvailable()                      # the test is meaningful: Qt did record the typing
    mask._save_btn.click()
    assert len(env.stored) == 1 and env.stored[0][0] == MARKER
    assert env.stored[0][1] == TODAY + timedelta(days=30)      # the first runtime choice
    assert mask._key.text() == ""
    assert mask._key.isUndoAvailable() is False
    assert mask._msg.text() == _TXT_SAVED
    assert mask._status.text() == "[stored] sentence"


def test_the_field_is_already_empty_while_store_key_runs(qtbot):
    env = Env()
    mask = env.build(qtbot)
    _type(mask, MARKER)
    mask._on_save()
    assert env.field_at_store == [""]


@pytest.mark.parametrize("choice,days", [("30 days", 30), ("90 days", 90), ("180 days", 180), ("1 year", 365)])
def test_the_runtime_choice_becomes_the_expiry_date(qtbot, choice, days):
    env = Env()
    mask = env.build(qtbot)
    mask._runtime.setCurrentText(choice)
    _type(mask, MARKER)
    mask._on_save()
    assert env.stored[0][1] == TODAY + timedelta(days=days)


def test_an_exact_date_is_accepted_with_spaces_around_it(qtbot):
    from app.key_mask import _TXT_CHOICE_DATE

    env = Env()
    mask = env.build(qtbot)
    mask._runtime.setCurrentText(_TXT_CHOICE_DATE)
    mask._date.setText(" 2027-03-01 ")
    _type(mask, MARKER)
    mask._on_save()
    assert env.stored[0][1] == date(2027, 3, 1)


@pytest.mark.parametrize("bad", ["2026-13-45", "20261231", "", "2026-12-16", "abc", "2026-12-1x"])
def test_a_bad_date_stops_before_the_key_is_read(qtbot, bad):
    from app.key_mask import _TXT_CHOICE_DATE

    env = Env()
    mask = env.build(qtbot)
    mask._runtime.setCurrentText(_TXT_CHOICE_DATE)
    mask._date.setText(bad)
    _type(mask, MARKER)
    mask._on_save()
    assert "store_key" not in env.calls
    assert mask._key.text() == MARKER                        # nothing was tried: the field keeps the text
    assert mask._msg.text() and (bad.strip() not in mask._msg.text() or not bad.strip())


@pytest.mark.parametrize("empty", ["", "   "])
def test_an_empty_key_is_refused(qtbot, empty):
    from app.key_mask import _TXT_PASTE

    env = Env()
    mask = env.build(qtbot)
    mask._key.setText(empty)
    mask._on_save()
    assert "store_key" not in env.calls
    assert mask._msg.text() == _TXT_PASTE
    assert mask._key.text() == empty                           # nothing was tried: the field stays as it was


def test_a_false_answer_is_never_reported_as_saved(qtbot):
    from app.key_mask import _TXT_NOT_SAVED

    env = Env()
    env.store_result = False
    mask = env.build(qtbot)
    _type(mask, MARKER)
    mask._on_save()
    assert mask._msg.text() == _TXT_NOT_SAVED and "saved." not in mask._msg.text().replace("not saved", "")
    assert mask._key.text() == "" and mask._key.isUndoAvailable() is False
    assert env.calls[-1] == "describe"                       # the state was read again, not guessed


def test_an_answer_that_is_not_exactly_true_is_a_failure(qtbot):
    from app.key_mask import _TXT_NOT_SAVED

    env = Env()
    env.store_result = 1
    mask = env.build(qtbot)
    _type(mask, MARKER)
    mask._on_save()
    assert mask._msg.text() == _TXT_NOT_SAVED


def test_an_exception_of_store_key_shows_the_type_name_only(qtbot):
    env = Env()
    env.store_error = RuntimeError(MARKER)
    mask = env.build(qtbot)
    _type(mask, MARKER)
    mask._on_save()
    assert "RuntimeError" in mask._msg.text() and MARKER not in mask._msg.text()
    assert mask._key.text() == "" and mask._key.isUndoAvailable() is False


@pytest.mark.parametrize("after", ["no_key", "unreadable"])
def test_saved_is_said_only_when_the_key_is_there_afterwards(qtbot, after):
    from app.key_mask import _TXT_NOT_KEPT

    env = Env()
    env.store_keeps = False
    mask = env.build(qtbot)
    env.state = _state(after)
    _type(mask, MARKER)
    mask._on_save()
    assert mask._msg.text() == _TXT_NOT_KEPT


def test_a_save_is_possible_for_an_expired_key_too(qtbot):
    env = Env(state="expired")
    mask = env.build(qtbot)
    _type(mask, MARKER)
    mask._on_save()
    assert env.stored and mask._status.text() == "[stored] sentence"


def test_the_folder_is_applied_again_right_before_the_key_is_stored(qtbot):
    env = Env()
    mask = env.build(qtbot)
    env.base_dir = "D:/test/other"                              # the settings were saved with another folder meanwhile
    _type(mask, MARKER)
    mask._on_save()
    assert ("apply", "D:/test/other") in env.calls
    assert env.calls.index(("apply", "D:/test/other")) < env.calls.index("store_key")


def test_a_folder_that_cannot_be_applied_keeps_the_key_in_the_field(qtbot):
    env = Env()
    mask = env.build(qtbot)
    env.apply_error = ValueError(MARKER)
    _type(mask, MARKER)
    mask._on_save()
    assert "store_key" not in env.calls
    assert mask._key.text() == MARKER
    assert "ValueError" in mask._msg.text() and MARKER not in mask._msg.text()


# ── 4. remove ───────────────────────────────────────────────────────────────────────────────────

def test_remove_asks_first_and_does_nothing_when_declined(qtbot):
    from app.key_mask import _TXT_ASK_REMOVE

    env = Env(state="stored")
    env.confirm_answer = False
    mask = env.build(qtbot)
    mask._on_remove()
    assert env.confirm_texts == [_TXT_ASK_REMOVE] and "clear_key" not in env.calls


def test_remove_when_confirmed_says_removed_only_after_a_fresh_read(qtbot):
    from app.key_mask import _TXT_REMOVED

    env = Env(state="stored")
    mask = env.build(qtbot)
    mask._on_remove()
    assert env.calls[-2:] == ["clear_key", "describe"]
    assert mask._msg.text() == _TXT_REMOVED and mask._status.text() == "[no_key] sentence"
    assert not mask._remove_btn.isEnabled()


def test_a_false_clear_is_never_reported_as_removed(qtbot):
    from app.key_mask import _TXT_NOT_REMOVED

    env = Env(state="stored")
    env.clear_result = False
    mask = env.build(qtbot)
    mask._on_remove()
    assert mask._msg.text() == _TXT_NOT_REMOVED


def test_a_true_clear_with_a_key_still_there_is_not_reported_as_removed(qtbot):
    from app.key_mask import _TXT_REMOVE_UNCONFIRMED

    env = Env(state="stored")
    env.clear_removes = False
    mask = env.build(qtbot)
    mask._on_remove()
    assert mask._msg.text() == _TXT_REMOVE_UNCONFIRMED and "removed." not in mask._msg.text().replace("not", "")


def test_the_folder_is_applied_again_right_before_the_key_is_removed(qtbot):
    env = Env(state="stored")
    mask = env.build(qtbot)
    env.base_dir = "D:/test/other"
    mask._on_remove()
    assert env.calls.index(("apply", "D:/test/other")) < env.calls.index("clear_key")


def test_an_exception_of_clear_key_shows_the_type_name_only(qtbot):
    env = Env(state="stored")
    env.clear_error = OSError(MARKER)
    mask = env.build(qtbot)
    mask._on_remove()
    assert "OSError" in mask._msg.text() and MARKER not in mask._msg.text()


def test_a_failing_confirm_counts_as_no(qtbot):
    env = Env(state="stored")
    env.confirm_error = RuntimeError(MARKER)
    mask = env.build(qtbot)
    mask._on_remove()
    assert "clear_key" not in env.calls


# ── 5. connection test ──────────────────────────────────────────────────────────────────────────

def test_the_test_runs_in_a_thread_and_reports_through_dispatch(qtbot):
    env = Env(state="stored")
    env.gate = threading.Event()
    mask = env.build(qtbot)
    mask._test_btn.click()
    assert not (mask._save_btn.isEnabled() or mask._test_btn.isEnabled() or mask._remove_btn.isEnabled())
    assert env.apply_ids[-1] == env.main_id                   # the folder was applied on the Main Thread, before the thread
    mask._on_test()                                           # a second start is ignored
    env.gate.set()
    _finish_test(mask, env)
    assert env.calls.count("test_connection") == 1
    assert env.test_ids[0] != env.main_id
    assert env.test_daemon == [True]                          # a daemon thread: it never holds the program open at its end
    assert mask._msg.text() == "fine"
    assert mask._save_btn.isEnabled() and mask._test_btn.isEnabled() and mask._remove_btn.isEnabled()


def test_a_failed_test_is_shown_as_the_fixed_text_of_the_api(qtbot):
    env = Env(state="stored")
    env.test_result = (False, "Garmin rejected the Personal API key (HTTP 401); check or recreate the key")
    mask = env.build(qtbot)
    mask._on_test()
    _finish_test(mask, env)
    assert mask._msg.text() == env.test_result[1]


def test_an_exception_in_the_test_shows_the_type_name_only(qtbot):
    env = Env(state="stored")
    env.test_error = RuntimeError(MARKER)
    mask = env.build(qtbot)
    mask._on_test()
    _finish_test(mask, env)
    assert "RuntimeError" in mask._msg.text() and MARKER not in mask._msg.text()
    assert mask._test_btn.isEnabled()


@pytest.mark.parametrize("bad", [None, 5, ("only one",), (True, None)])
def test_an_unusable_answer_is_a_fixed_sentence(qtbot, bad):
    env = Env(state="stored")
    env.test_result = bad
    mask = env.build(qtbot)
    mask._on_test()
    _finish_test(mask, env)
    assert mask._msg.text()
    assert mask._test_btn.isEnabled()


def test_save_and_remove_do_nothing_while_a_test_runs(qtbot):
    env = Env(state="stored")
    env.gate = threading.Event()
    mask = env.build(qtbot)
    mask._on_test()
    _type(mask, MARKER)
    mask._on_save()
    mask._on_remove()
    assert "store_key" not in env.calls and "clear_key" not in env.calls
    assert mask._key.text() == MARKER
    env.gate.set()
    _finish_test(mask, env)


def test_an_answer_for_a_deleted_widget_is_dropped(qtbot):
    from PyQt6 import sip

    env = Env(state="stored")
    mask = env.build(qtbot, register=False)                   # deleted below on purpose: qtbot must not close it again
    sip.delete(mask)
    mask._test_done(True, "late answer")                      # must not raise


def test_the_folder_is_applied_again_before_the_test_thread_starts(qtbot):
    env = Env(state="stored")
    mask = env.build(qtbot)
    env.base_dir = "D:/test/other"
    mask._on_test()
    _finish_test(mask, env)
    assert env.calls.index(("apply", "D:/test/other")) < env.calls.index("test_connection")
    assert env.apply_ids[-1] == env.main_id


def test_a_slot_called_directly_while_a_test_runs_does_nothing(qtbot):
    env = Env(state="stored")
    env.gate = threading.Event()
    mask = env.build(qtbot)
    mask._on_test()
    n_apply = len([c for c in env.calls if isinstance(c, tuple)])
    for call in (mask._on_save, mask._on_remove, mask._on_test):
        call()
    assert len([c for c in env.calls if isinstance(c, tuple)]) == n_apply        # not even the folder was applied again
    env.gate.set()
    _finish_test(mask, env)


def test_a_test_answer_with_the_key_in_it_is_shown_as_it_is_the_fixed_text_of_the_api(qtbot):
    # Decision: the text of test_connection() is shown as it comes (the API module guarantees fixed sentences, never the
    # key); only exception messages are cut down to the type name. A stand-in that breaks the guarantee shows what it returns.
    env = Env(state="stored")
    env.test_result = (False, "fixed sentence")
    mask = env.build(qtbot)
    mask._on_test()
    _finish_test(mask, env)
    assert mask._msg.text() == "fixed sentence"


# ── 6. the key never shows up ───────────────────────────────────────────────────────────────────

def test_the_key_is_in_no_text_log_or_output(qtbot, caplog, capsys):
    caplog.set_level(0)
    env = Env()
    mask = env.build(qtbot)
    _type(mask, MARKER)
    mask._on_save()                                           # success
    env.store_result = False
    _type(mask, MARKER)
    mask._on_save()                                           # False
    env.store_error = RuntimeError(MARKER)
    _type(mask, MARKER)
    mask._on_save()                                           # exception
    env.store_error = None
    env.test_error = RuntimeError(MARKER)
    mask._on_test()
    _finish_test(mask, env)
    mask._on_remove()
    mask.refresh()
    assert not any(MARKER in t for t in _all_texts(mask))
    assert MARKER not in caplog.text
    out = capsys.readouterr()
    assert MARKER not in out.out and MARKER not in out.err
    assert MARKER not in repr(vars(mask))
    assert [k for k, _ in env.stored] == [MARKER] * 3         # the only place the key went: the three store_key calls


def test_the_mask_keeps_no_copy_of_the_key(qtbot):
    env = Env()
    mask = env.build(qtbot)
    _type(mask, MARKER)
    mask._on_save()
    held = [v for v in vars(mask).values() if isinstance(v, (str, bytes, list, tuple, dict))]
    assert not any(MARKER in repr(v) for v in held)


# ── 7. another operation is running (K5) ───────────────────────────────────────────────────────

def _buttons(mask):
    return (mask._status.text(), mask._save_btn.isEnabled(), mask._test_btn.isEnabled(), mask._remove_btn.isEnabled())


def test_save_while_busy_does_nothing_and_keeps_the_key_in_the_field(qtbot):
    from app.key_mask import _TXT_BUSY, _TXT_SAVED

    env = Env(state="no_key")
    mask = env.build(qtbot, is_busy=env.is_busy, colors={"text": "#111111", "warn": "#ff0000"})
    assert env.busy_calls == 0                                # building asks nothing: the mask was not ready yet
    before, shown = list(env.calls), _buttons(mask)
    env.busy = True
    _type(mask, MARKER)
    mask._on_save()
    assert env.calls == before and env.stored == []           # no folder applied, no state read, nothing stored
    assert mask._key.text() == MARKER                         # the field is left as it is
    assert mask._msg.text() == _TXT_BUSY and "#ff0000" in mask._msg.styleSheet()
    assert _buttons(mask) == shown
    env.busy = False
    mask._on_save()
    assert [k for k, _ in env.stored] == [MARKER] and mask._msg.text() == _TXT_SAVED and mask._key.text() == ""


def test_remove_while_busy_does_not_ask_and_removes_nothing(qtbot):
    from app.key_mask import _TXT_BUSY, _TXT_REMOVED

    env = Env(state="stored")
    mask = env.build(qtbot, is_busy=env.is_busy)
    before, shown = list(env.calls), _buttons(mask)
    env.busy = True
    mask._on_remove()
    assert env.calls == before and env.confirm_texts == []
    assert mask._msg.text() == _TXT_BUSY and _buttons(mask) == shown
    env.busy = False
    mask._on_remove()
    assert env.calls.count("clear_key") == 1 and mask._msg.text() == _TXT_REMOVED


def test_test_while_busy_starts_no_thread(qtbot):
    from app.key_mask import _TXT_BUSY

    env = Env(state="stored")
    mask = env.build(qtbot, is_busy=env.is_busy)
    before, shown = list(env.calls), _buttons(mask)
    env.busy = True
    mask._on_test()
    assert env.calls == before and mask._thread is None and mask._testing is False
    assert mask._msg.text() == _TXT_BUSY and _buttons(mask) == shown
    env.busy = False
    mask._on_test()
    _finish_test(mask, env)
    assert env.calls.count("test_connection") == 1 and mask._msg.text() == "fine"


def test_each_action_asks_once_and_runs_when_nothing_else_runs(qtbot):
    env = Env(state="no_key")
    mask = env.build(qtbot, is_busy=env.is_busy)
    _type(mask, MARKER)
    mask._on_save()
    assert env.busy_calls == 1
    mask._on_test()
    _finish_test(mask, env)
    assert env.busy_calls == 2
    mask._on_remove()
    assert env.busy_calls == 3
    mask.refresh()
    assert env.busy_calls == 4                                # the mask is ready: refresh asks as well
    assert env.calls.count("store_key") == env.calls.count("test_connection") == env.calls.count("clear_key") == 1


@pytest.mark.parametrize("answer", [True, None, 1, 0, "no", ""])
def test_only_exactly_false_means_not_busy(qtbot, answer):
    from app.key_mask import _TXT_BUSY

    env = Env(state="stored")
    mask = env.build(qtbot, is_busy=lambda: answer)
    before = list(env.calls)
    mask._on_test()
    assert env.calls == before and mask._msg.text() == _TXT_BUSY


def test_a_failing_is_busy_counts_as_busy_and_shows_the_type_name_only(qtbot):
    from app.key_mask import _TXT_BUSY_ERR

    env = Env(state="stored")
    env.busy_error = RuntimeError(MARKER)
    mask = env.build(qtbot, is_busy=env.is_busy)
    before = list(env.calls)
    _type(mask, MARKER)
    for call in (mask._on_save, mask._on_remove, mask._on_test):
        call()
    assert env.calls == before and env.stored == [] and mask._thread is None
    assert mask._msg.text() == _TXT_BUSY_ERR.format(name="RuntimeError")
    assert MARKER not in mask._msg.text() and mask._key.text() == MARKER


def test_refresh_while_busy_keeps_what_is_shown_and_applies_nothing(qtbot):
    from app.key_mask import _TXT_BUSY_REFRESH

    env = Env(state="stored")
    mask = env.build(qtbot, is_busy=env.is_busy, colors={"text": "#111111", "warn": "#ff0000"})
    before, shown = list(env.calls), _buttons(mask)
    env.busy = True
    env.state = _state("expired")                             # the key changed meanwhile ...
    env.base_dir = "D:/test/other"                            # ... and so did the saved folder
    result = mask.refresh()
    assert env.calls == before                                # neither get_base_dir nor apply nor describe
    assert result["state"] == "stored" and _buttons(mask) == shown
    assert mask._msg.text() == _TXT_BUSY_REFRESH and "#ff0000" not in mask._msg.styleSheet()   # information, no warning
    env.busy = False
    mask.refresh()
    assert ("apply", "D:/test/other") in env.calls and mask._status.text() == "[expired] sentence"


def test_a_mask_that_never_was_ready_still_prepares_on_refresh_while_busy(qtbot):
    env = Env(base_dir="", state="stored")
    env.busy = True
    mask = env.build(qtbot, is_busy=env.is_busy)
    assert mask._ready is False
    env.base_dir = "D:/test/archive"
    mask.refresh()                                            # the mask would stay locked otherwise (decision S2)
    assert ("apply", "D:/test/archive") in env.calls and mask._ready is True
    assert env.busy_calls == 0


def test_a_mask_whose_last_prepare_failed_prepares_again_on_refresh_while_busy(qtbot):
    env = Env(state="stored")
    mask = env.build(qtbot, is_busy=env.is_busy)
    env.base_dir = ""
    mask.refresh()                                            # not busy: the prepare fails, the mask is not ready any more
    assert mask._ready is False
    env.busy = True
    env.base_dir = "D:/test/archive"
    mask.refresh()                                            # the mask would stay locked otherwise (decision S2)
    assert mask._ready is True and env.calls.count(("apply", "D:/test/archive")) == 2


def test_refresh_with_a_failing_is_busy_keeps_the_state(qtbot):
    from app.key_mask import _TXT_BUSY_ERR

    env = Env(state="stored")
    mask = env.build(qtbot, is_busy=env.is_busy)
    before, shown = list(env.calls), _buttons(mask)
    env.busy_error = KeyError(MARKER)
    mask.refresh()
    assert env.calls == before and _buttons(mask) == shown
    assert mask._msg.text() == _TXT_BUSY_ERR.format(name="KeyError") and MARKER not in mask._msg.text()


def test_while_a_test_runs_the_busy_question_is_not_asked(qtbot):
    env = Env(state="stored")
    env.gate = threading.Event()
    mask = env.build(qtbot, is_busy=env.is_busy)
    mask._on_test()
    asked = env.busy_calls
    for call in (mask._on_save, mask._on_remove, mask._on_test):
        call()
    assert env.busy_calls == asked
    env.gate.set()
    _finish_test(mask, env)


def test_without_is_busy_the_mask_is_never_busy(qtbot):
    env = Env(state="stored")
    mask = env.build(qtbot)
    env.busy = True                                           # nobody asks
    mask.refresh()
    mask._on_test()
    _finish_test(mask, env)
    assert env.busy_calls == 0 and env.calls.count("test_connection") == 1 and mask._msg.text() == "fine"
