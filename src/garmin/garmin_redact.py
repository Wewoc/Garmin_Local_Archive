#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_redact.py

Leaf-Node — secret redaction for log output.
Replaces the live GARMIN_EMAIL / GARMIN_PASSWORD values and every secret that was
registered with register_secret() (the Personal API key, later tokens) with readable
placeholders before text reaches any log sink (file, GUI widget, clipboard).

Rules:
- Only import: garmin_config (for live credential values).
- No file I/O, no logging setup of its own. One exception to "no logging setup" (v1.7.9.2,
  P1b): register_secret() puts a RedactFilter on every handler of the root logger that has
  none yet, so that a console handler set up with logging.basicConfig() before the
  registration cannot print the secret.
- redact() reads the cfg values fresh on every call — no caching — so it follows any
  importlib.reload(cfg) automatically.

What is protected, and what is not:
- Protected: log records that reach a handler with a RedactFilter — the handlers the callers
  attach it to, and every root-logger handler that existed when a secret was registered.
- NOT protected: a handler that is attached to the root logger only AFTER the registration
  (it gets no filter; call register_secret() again or attach a RedactFilter yourself), handlers
  on a logger that does not propagate to the root, print(), direct writes to stdout/stderr and
  an unhandled traceback (sys.excepthook, crash handlers). Secrets must therefore not be
  printed or written to a stream by their users in the first place.
- The registry of further secrets is deliberate process state with this module as its
  owner (v1.7.9.2): process-local, never written to a file, not touched by
  importlib.reload(cfg), gone when the process ends. It is replaced as a whole
  (an immutable tuple, copy-on-write), so a reader in another thread (the shared T3
  process) always sees a complete registry, never a half-updated one.
"""

import logging
import threading

import garmin_config as cfg

# A value shorter than this is not registered: it would also hit unrelated text.
MIN_SECRET_LENGTH = 8

# Registered secrets as ((value, label), ...), the longest value first (so a value that
# contains a shorter one is replaced as a whole). Never mutated: register_secret() and
# clear_secrets() build a new tuple and swap it in; _registry_lock serialises the writers.
_registry: tuple = ()
_registry_lock = threading.Lock()


def register_secret(value, label: str = "SECRET") -> bool:
    """
    Registers a secret for redact(): from now on every occurrence of `value` in a text
    becomes "[<label>]". Returns True when it was registered, False for a value that is
    not text, empty or shorter than MIN_SECRET_LENGTH (not registered). Registering the
    same value again replaces its label. The value itself is never logged.

    After a successful registration every handler of the root logger that has no RedactFilter
    yet gets one (see the module docstring for what that does not cover). This runs outside of
    _registry_lock: it only touches the handlers, not the registry.
    """
    global _registry
    if not isinstance(value, str) or len(value) < MIN_SECRET_LENGTH:
        return False
    with _registry_lock:
        kept = tuple(entry for entry in _registry if entry[0] != value)
        _registry = tuple(sorted(kept + ((value, str(label)),), key=lambda entry: len(entry[0]), reverse=True))
    _guard_root_handlers()
    return True


def _guard_root_handlers() -> None:
    """Puts a RedactFilter on every handler of the root logger that has none (one filter per handler, never a second)."""
    for handler in list(logging.getLogger().handlers):
        if not any(isinstance(f, RedactFilter) for f in list(handler.filters)):
            handler.addFilter(RedactFilter())


def clear_secrets() -> None:
    """Empties the registry of registered secrets (GARMIN_EMAIL / GARMIN_PASSWORD are not part of it)."""
    global _registry
    with _registry_lock:
        _registry = ()


def redact(text: str) -> str:
    """
    Replaces the current GARMIN_EMAIL / GARMIN_PASSWORD value (if non-empty), then every
    registered secret (longest first), with a readable placeholder. Exact-value match
    only — no pattern matching on unknown exception text.
    """
    if not isinstance(text, str):
        return text

    email    = getattr(cfg, "GARMIN_EMAIL", "") or ""
    password = getattr(cfg, "GARMIN_PASSWORD", "") or ""

    if password:
        text = text.replace(password, "[GARMIN_PASSWORD]")
    if email:
        text = text.replace(email, "[GARMIN_EMAIL]")
    for value, label in _registry:   # one read of the tuple: a snapshot, whatever another thread does
        text = text.replace(value, f"[{label}]")
    return text


def _redact_arg(arg):
    """
    A log argument: text is redacted; an exception object (log.error("%s", e)) is replaced by
    its redacted text when the redaction changes str(arg) (so %s and %r no longer show the
    secret), otherwise the object stays. If str(arg) itself raises, the object stays.
    Anything else is returned as it is.
    """
    if isinstance(arg, str):
        return redact(arg)
    if isinstance(arg, BaseException):
        try:
            text = str(arg)
        except Exception:
            return arg
        redacted = redact(text)
        return redacted if redacted != text else arg
    return arg


class RedactFilter(logging.Filter):
    """
    logging.Filter — redacts GARMIN_EMAIL / GARMIN_PASSWORD and the registered secrets
    from every LogRecord that passes through: the message, the arguments (text, and
    exception objects as arguments, see _redact_arg) and the traceback (exc_text; a
    traceback that is still only exc_info is rendered like logging.Formatter does and
    stored redacted in exc_text, so the traceback stays visible, only redacted).
    record.msg that is an exception object itself is not touched. Always returns True
    (never suppresses a record) — only mutates its text content.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact(record.msg)
        if isinstance(record.args, tuple) and record.args:
            record.args = tuple(_redact_arg(a) for a in record.args)
        elif isinstance(record.args, dict):
            # logging unwraps a single dict argument into record.args itself —
            # iterating it as a tuple would turn it into its keys.
            record.args = {k: _redact_arg(v) for k, v in record.args.items()}
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        elif record.exc_info:
            try:
                record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
            except Exception:
                # A traceback that cannot be rendered cannot be redacted either: do not let it through raw.
                record.exc_text = "(traceback could not be rendered for redaction)"
        return True