#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
app/key_mask.py

The key mask of variant B: where the user pastes, tests and removes the Personal API key (v1.7.9.7, block P6d-2a).
A leaf: one widget, KeyMask, and nothing else. It is NOT wired into a panel yet (P6d-2b does that, in variant B only).

Every action is a function handed in by the caller; this module imports no key store, no API module, no garmin_config
and no archive_env. Only key_status (the pure state model: describe(), expiry_from_choice(), RUNTIME_CHOICES) is imported
here, and it is the only importer of key_status (guard 7h in tests/test_static.py).

KeyMask(parent=None, *, get_base_dir, apply_base_dir, store_key, clear_key, test_connection, dispatch, confirm,
        describe=None, colors=None, today=None, is_busy=None)
    get_base_dir()          the SAVED data folder of the settings (not the text field of the settings panel)
    apply_base_dir(text)    points the process at that folder (archive_env.apply_base_dir); called on the Main Thread
                            before every key action, because the key store lives in cfg.LOG_DIR
    store_key(key, expires) -> bool       garmin_personal_key.store_key
    clear_key() -> bool                   garmin_personal_key.clear_key
    test_connection() -> (bool, text)     garmin_personal_api.test_connection (it reads the stored key itself)
    dispatch(fn)            runs fn on the Main Thread (app._dispatch); the connection test reports back through it
    confirm(text) -> bool   asks the user (a message box); used before the key is removed
    describe()              default key_status.describe; replaced by a stand-in in tests
    colors                  optional dict with "text", "text2" and "warn" (colour names); without it the widget inherits
    today                   a date for the expiry arithmetic (tests); default: the real date
    is_busy() -> bool       True while another operation runs (a sync, a context sync, a repair). Optional: without it the
                            mask is never busy. Anything but exactly False counts as busy, and so does an exception
                            (the safe side).

The key
    The key is typed or pasted into a QLineEdit in password mode. In password mode Qt keeps no undo history after clear()
    (measured; in normal mode it does, and Ctrl+Z would bring the key back), so the field is always a password field.
    _on_save() reads the text into one local variable, clears the field at once and hands the key to store_key; the
    variable is dropped when the method ends. The key is never kept in an attribute, never passed to describe, dispatch
    or confirm, never logged, printed or written; no setting holds it.
    An invalid expiry date is refused BEFORE the key is read: the field then keeps what the user typed (nothing was
    tried). After every real attempt (store_key was called) the field is empty, success or not.

What the mask says
    Only fixed English sentences (the _TXT_* constants), the fixed sentence of key_status.describe() / expiry_from_choice()
    / test_connection(), and the NAME of an exception type. Never the text of an exception, never a path.
    "Key saved." is said only when a fresh describe() shows a stored key afterwards; "Key removed." only when it shows
    no key. A store_key or clear_key that answers anything but True, or raises, is never reported as done.

Handlers
    Every action first applies the SAVED data folder again (unless another operation runs, see below; the settings can have been saved since the mask was built; the key
    store lives in cfg.LOG_DIR and the key module reads it at the time of the call). If that fails, nothing else happens and
    the field is left alone. The handlers do not rely on a disabled button: _on_save, _on_remove and _on_test also return at once
    while a test runs (a slot can be called directly).
    Right after the test check, and before the folder is applied, every action asks is_busy(). While another operation runs, apply_base_dir would reload
    garmin_config for the whole process under its feet; so the action says so (_TXT_BUSY, or _TXT_BUSY_ERR with the type
    name when is_busy itself fails) and does nothing else: the folder is not applied, the key field stays as it is, nothing
    is read, stored, removed or tested. refresh() does the same once the mask has been ready (a usable folder was applied):
    it keeps what is shown and says _TXT_BUSY_REFRESH. A mask that is not ready (it never was, or its last prepare failed,
    e.g. an empty saved folder) still prepares on refresh() (it would stay locked otherwise); that is the one call that can
    reload the config during a run, and only until a prepare succeeds.
    describe() is cleaned: a stand-in answer without the expected keys is shown as "unreadable".
    Where the result of the connection test goes into the app log is decided by the caller (P6d-2b wraps test_connection);
    this module has no log of its own.

Connection test
    One daemon thread per test; the button is locked meanwhile and a second click does nothing. The thread calls
    test_connection() and reports (ok, text) through dispatch; it touches no widget. If the widget is gone when the answer
    arrives, the answer is dropped.

Costs: describe() reads the key file once (PBKDF2, about 0.3 s on the development machine); it runs when the mask is
built and after every action, never per keystroke.
"""

import threading

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from . import key_status

_TXT_CHOICE_DATE = "Date..."

_TXT_NO_FOLDER = "Set and save the data folder first."
_TXT_FOLDER_ERR = "The data folder could not be applied ({name})."
_TXT_STATE_ERR = "The state of the Personal API key could not be read."
_TXT_PASTE = "Paste the key first."
_TXT_SAVED = "Key saved."
_TXT_NOT_SAVED = "Key not saved (the key store could not be written); paste the key again."
_TXT_NOT_SAVED_ERR = "Key not saved ({name}); paste the key again."
_TXT_NOT_KEPT = "The key store did not keep the key; paste the key again."
_TXT_ASK_REMOVE = "Remove the stored Personal API key? A new key has to be created on the Garmin Connect website."
_TXT_REMOVED = "Key removed."
_TXT_NOT_REMOVED = "Key not removed (the key store could not be changed)."
_TXT_REMOVE_UNCONFIRMED = "Key removal could not be confirmed (a key is still stored); try again."
_TXT_NOT_REMOVED_ERR = "Key not removed ({name})."
_TXT_TESTING = "Testing the connection ..."
_TXT_TEST_ERR = "Unexpected error ({name})"
_TXT_TEST_NO_ANSWER = "The connection test gave no usable answer."
_TXT_BUSY = "Another operation is still running; please wait."
_TXT_BUSY_ERR = "Whether another operation is running could not be read ({name}); nothing was changed."
_TXT_BUSY_REFRESH = "Another operation is still running; the key state is read again at the next action."

_TXT_TIP_KEY = ("Paste the key from the Garmin Connect website. "
                "The key stays in the clipboard until you copy something else.")
_TXT_HINT_KEY = "Personal API key"
_URL_KEY = "https://connect.garmin.com/app/settings/personalApiToken"      # where the user creates the key
_TXT_LINK_KEY = "\u2192 Create your key at Garmin Connect"
_HTML_LINK = '<a href="{url}"{style}>{text}</a>'
_TXT_HINT_DATE = "YYYY-MM-DD"
_TXT_TIP_RUNTIME = "The runtime you chose when you created the key on the Garmin Connect website."

_USABLE = ("stored", "expiring", "expired")        # states in which a key is there


def _clean_state(state) -> dict:
    """describe() as the mask uses it: only the keys it needs, with safe defaults. Anything else is "unreadable"."""
    if not isinstance(state, dict) or not isinstance(state.get("text"), str) or not isinstance(state.get("state"), str):
        return _unreadable_state()
    return {"state": state["state"], "text": state["text"], "warn": bool(state.get("warn")),
            "can_save": bool(state.get("can_save")), "can_test": bool(state.get("can_test")),
            "can_remove": bool(state.get("can_remove"))}


def _unreadable_state() -> dict:
    """The state shown when describe() itself fails (the real one never does)."""
    return {"state": "unreadable", "expires": None, "days_left": None, "text": _TXT_STATE_ERR, "warn": True,
            "can_save": True, "can_test": False, "can_remove": True}


class KeyMask(QWidget):
    """The key mask (see the module docstring)."""

    def __init__(self, parent=None, *, get_base_dir, apply_base_dir, store_key, clear_key, test_connection,
                 dispatch, confirm, describe=None, colors=None, today=None, is_busy=None):
        super().__init__(parent)
        self._get_base_dir = get_base_dir
        self._apply_base_dir = apply_base_dir
        self._store_key = store_key
        self._clear_key = clear_key
        self._test_connection = test_connection
        self._dispatch = dispatch
        self._confirm = confirm
        self._describe = describe if describe is not None else key_status.describe
        self._colors = colors if isinstance(colors, dict) else {}
        self._today = today
        self._is_busy = is_busy
        self._testing = False
        self._thread = None
        self._state = _unreadable_state()
        self._ready = False                         # the data folder was applied by the last _prepare()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._status = QLabel("")
        self._status.setTextFormat(Qt.TextFormat.PlainText)     # texts come from other modules: never read as rich text
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        self._key = QLineEdit()
        self._key.setEchoMode(QLineEdit.EchoMode.Password)      # Qt keeps no undo history in this mode
        self._key.setPlaceholderText(_TXT_HINT_KEY)
        self._key.setToolTip(_TXT_TIP_KEY)
        layout.addWidget(self._key)

        color = self._colors.get("text")                        # the default link blue is unreadable on a dark theme
        style = f' style="color: {color};"' if isinstance(color, str) and color else ""
        self._link = QLabel(_HTML_LINK.format(url=_URL_KEY, style=style, text=_TXT_LINK_KEY))
        self._link.setTextFormat(Qt.TextFormat.RichText)        # a constant of this module, never text from outside
        self._link.setOpenExternalLinks(True)
        self._link.setToolTip(_URL_KEY)
        layout.addWidget(self._link)

        row = QHBoxLayout()
        self._runtime = QComboBox()
        self._runtime.addItems(list(key_status.RUNTIME_CHOICES) + [_TXT_CHOICE_DATE])
        self._runtime.setToolTip(_TXT_TIP_RUNTIME)
        self._runtime.currentTextChanged.connect(self._on_runtime_changed)
        row.addWidget(self._runtime)
        self._date = QLineEdit()
        self._date.setPlaceholderText(_TXT_HINT_DATE)
        self._date.setVisible(False)
        row.addWidget(self._date)
        layout.addLayout(row)

        buttons = QHBoxLayout()
        self._save_btn = QPushButton("Save key")
        self._test_btn = QPushButton("Test connection")
        self._remove_btn = QPushButton("Remove key")
        self._save_btn.clicked.connect(self._on_save)
        self._test_btn.clicked.connect(self._on_test)
        self._remove_btn.clicked.connect(self._on_remove)
        for button in (self._save_btn, self._test_btn, self._remove_btn):
            buttons.addWidget(button)
        layout.addLayout(buttons)

        self._msg = QLabel("")
        self._msg.setTextFormat(Qt.TextFormat.PlainText)
        self._msg.setWordWrap(True)
        layout.addWidget(self._msg)

        self.refresh()

    # ── display helpers (Main Thread only) ───────────────────────────────────────────────────────

    def _paint(self, label, warn: bool) -> None:
        color = self._colors.get("warn" if warn else "text")
        label.setStyleSheet(f"color: {color};" if isinstance(color, str) and color else "")

    def _say(self, text: str, warn: bool = False) -> None:
        self._msg.setText(text)
        self._paint(self._msg, warn)

    def _apply_state(self) -> None:
        """Status line and buttons from self._state; while a test runs all three buttons are locked."""
        state = self._state
        self._status.setText(state["text"])
        self._paint(self._status, bool(state["warn"]))
        free = self._ready and not self._testing
        self._save_btn.setEnabled(free and bool(state["can_save"]))
        self._test_btn.setEnabled(free and bool(state["can_test"]))
        self._remove_btn.setEnabled(free and bool(state["can_remove"]))

    def _on_runtime_changed(self, text: str) -> None:
        self._date.setVisible(text == _TXT_CHOICE_DATE)

    # ── the data folder and the state ────────────────────────────────────────────────────────────

    def _prepare(self):
        """Apply the saved data folder. Returns None when it worked, else the fixed sentence to show."""
        self._ready = False
        try:
            base_dir = self._get_base_dir()
        except Exception as e:                      # noqa: BLE001 — only the type name is shown
            return _TXT_FOLDER_ERR.format(name=type(e).__name__)
        if type(base_dir) is not str or not base_dir.strip():
            return _TXT_NO_FOLDER
        try:
            self._apply_base_dir(base_dir)
        except Exception as e:                      # noqa: BLE001
            return _TXT_FOLDER_ERR.format(name=type(e).__name__)
        self._ready = True
        return None

    def _busy_text(self, plain=_TXT_BUSY):
        """None when no other operation runs (or no is_busy was handed in), else the fixed sentence to show."""
        if self._is_busy is None:
            return None
        try:
            busy = self._is_busy()
        except Exception as e:                      # noqa: BLE001 — only the type name is shown; unknown counts as busy
            return _TXT_BUSY_ERR.format(name=type(e).__name__)
        return None if busy is False else plain

    def _reload_state(self) -> dict:
        """describe() once (one read of the key file), then status line and buttons."""
        try:
            state = _clean_state(self._describe())
        except Exception:                           # noqa: BLE001 — the real describe never raises; a stand-in might
            state = _unreadable_state()
        self._state = state
        self._apply_state()
        return state

    def _show_problem(self, problem: str) -> None:
        """No usable data folder: say why and lock every button. Nothing of the key store is touched."""
        state = _unreadable_state()
        state["text"] = problem
        state["can_save"] = state["can_remove"] = False
        self._state = state
        self._apply_state()

    def refresh(self) -> dict:
        """Apply the saved data folder and read the state of the key. Without a usable folder nothing else happens.
        Once the mask was ready and another operation runs, nothing is applied or read: what is shown stays."""
        if self._ready:
            busy = self._busy_text(_TXT_BUSY_REFRESH)
            if busy is not None:
                self._say(busy)
                return self._state
        problem = self._prepare()
        if problem is not None:
            self._show_problem(problem)
            self._say("")
            return self._state
        return self._reload_state()

    # ── save ─────────────────────────────────────────────────────────────────────────────────────

    def _on_save(self) -> None:
        if self._testing:
            return
        busy = self._busy_text()
        if busy is not None:                        # another operation runs: nothing is applied, read, stored or tested
            self._say(busy, warn=True)
            return
        problem = self._prepare()
        if problem is not None:
            self._show_problem(problem)
            self._say(problem, warn=True)
            return
        choice = self._runtime.currentText()
        if choice == _TXT_CHOICE_DATE:
            choice = self._date.text().strip()
        try:
            expires = key_status.expiry_from_choice(choice, self._today)
        except ValueError as e:                     # fixed texts of key_status; the field keeps what the user typed
            self._say(str(e), warn=True)
            return
        key = self._key.text()
        if not key.strip():
            self._say(_TXT_PASTE, warn=True)
            return
        self._key.clear()                           # at once; success or not, the field is empty from here on
        stored, name = False, None
        try:
            stored = self._store_key(key, expires) is True
        except Exception as e:                      # noqa: BLE001 — only the type name is shown, never the text
            name = type(e).__name__
        key = None                                  # the one local copy is dropped
        state = self._reload_state()
        if stored and state["state"] in _USABLE:
            self._say(_TXT_SAVED)
        elif stored:
            self._say(_TXT_NOT_KEPT, warn=True)
        elif name is not None:
            self._say(_TXT_NOT_SAVED_ERR.format(name=name), warn=True)
        else:
            self._say(_TXT_NOT_SAVED, warn=True)

    # ── remove ───────────────────────────────────────────────────────────────────────────────────

    def _on_remove(self) -> None:
        if self._testing:
            return
        busy = self._busy_text()
        if busy is not None:                        # another operation runs: nothing is applied, read, stored or tested
            self._say(busy, warn=True)
            return
        problem = self._prepare()
        if problem is not None:
            self._show_problem(problem)
            self._say(problem, warn=True)
            return
        try:
            if not self._confirm(_TXT_ASK_REMOVE):
                return
        except Exception:                           # noqa: BLE001 — a failing dialog counts as "no"
            return
        removed, name = False, None
        try:
            removed = self._clear_key() is True
        except Exception as e:                      # noqa: BLE001
            name = type(e).__name__
        state = self._reload_state()
        if removed and state["state"] == "no_key":
            self._say(_TXT_REMOVED)
        elif name is not None:
            self._say(_TXT_NOT_REMOVED_ERR.format(name=name), warn=True)
        elif removed:
            self._say(_TXT_REMOVE_UNCONFIRMED, warn=True)
        else:
            self._say(_TXT_NOT_REMOVED, warn=True)

    # ── connection test ──────────────────────────────────────────────────────────────────────────

    def _on_test(self) -> None:
        if self._testing:
            return
        busy = self._busy_text()
        if busy is not None:                        # another operation runs: nothing is applied, read, stored or tested
            self._say(busy, warn=True)
            return
        problem = self._prepare()
        if problem is not None:
            self._show_problem(problem)
            self._say(problem, warn=True)
            return
        self._testing = True
        self._apply_state()
        self._say(_TXT_TESTING)
        test_connection, dispatch = self._test_connection, self._dispatch

        def _work():                                # worker thread: no widget is touched here
            try:
                ok, text = test_connection()
                if not isinstance(text, str):
                    ok, text = False, _TXT_TEST_NO_ANSWER
            except Exception as e:                  # noqa: BLE001 — only the type name, never the text
                ok, text = False, _TXT_TEST_ERR.format(name=type(e).__name__)
            dispatch(lambda: self._test_done(bool(ok), text))

        self._thread = threading.Thread(target=_work, daemon=True)
        self._thread.start()

    def _test_done(self, ok: bool, text: str) -> None:
        """Main Thread: the answer of the connection test. Dropped when the widget is already gone."""
        try:
            self._testing = False
            self._apply_state()
            self._say(text, warn=not ok)
        except RuntimeError:                        # the C++ widget was deleted while the test ran
            pass
