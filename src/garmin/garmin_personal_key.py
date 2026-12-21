#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_personal_key.py

Personal API key store — sole authority over the encrypted Garmin Personal API key
(v1.7.9.2, block P1a). Same protection as the Garmin token (garmin_security.py), but its
own file, its own Windows Credential Manager entry and its own AES key, so the two never
share a secret.

Responsibilities:
  - store_key()    encrypt the key (with an optional expiry date) into personal_key.enc
  - get_key_status() / load_key()  decrypt it again; the key is registered with
                   garmin_redact so that it cannot reach a log line
  - get_expiry() / days_until_expiry() / expiry_warning()  the stored expiry date, a warning a week ahead
  - key_info()     the state and the expiry date in ONE read, never the key (the key mask, v1.7.9.7, P6d-0)
  - clear_key()    remove the file and the Credential Manager entry

Design:
  - File: <LOG_DIR>/personal_key.enc = salt (16) + nonce (12) + AES-256-GCM ciphertext of the
    JSON {"key": str, "expires": "YYYY-MM-DD" or null}. The AES key is derived from the secret
    in the Credential Manager with garmin_security._derive_aes_key (PBKDF2, as for the token).
  - Secret: GarminLocalArchive / personal_api_enc_key — 64 hex characters from os.urandom(32),
    created on the first store_key() and reused afterwards (never replaced while it exists:
    a replaced secret would make an existing file unreadable). NOT token_enc_key.
  - The file lives in LOG_DIR next to quality_log.json. Mirror and backups collect named files
    only (garmin_container._classify_file, the BackupKind patterns), never the whole folder, so
    personal_key.enc is in neither (pinned by test_personal_key.py).
  - No silent fallback to plaintext. An error text of this module never contains the key, the
    secret or an exception message (those can quote the key): only fixed text and the name of
    the exception type. Nothing here logs the key.
  - The file is written through atomic_io (the one atomic-write helper of the project).
  - key_info() is the read for a caller that needs only the state and the date: one decryption, a result built from
    the expiry date alone, no registration with garmin_redact (it hands out no key). get_expiry() answers None for
    every failed read, the same as for "no date saved"; key_info() tells the two apart.

Imports: garmin_config, garmin_redact and keyring only inside the functions (a module-level
import of garmin_config freezes BASE_DIR at import time, see daily_update.py; keyring is
imported lazily like in garmin_security). Module level: the standard library, atomic_io and
garmin_security (the latter has no module-level project import).

No GUI logic. The single writer of personal_key.enc.
"""

import json
import logging
import os
import re
from datetime import date, datetime

import atomic_io as aio
import garmin_security as _security

log = logging.getLogger(__name__)

KEYRING_SERVICE       = _security.KEYRING_SERVICE      # the one service name of the project (no further literal)
KEYRING_PERSONAL_USER = "personal_api_enc_key"         # own WCM entry; token_enc_key belongs to garmin_security
KEY_FILE_NAME         = "personal_key.enc"
REDACT_LABEL          = "PERSONAL_API_KEY"             # placeholder in log text: [PERSONAL_API_KEY]
EXPIRY_WARNING_DAYS   = 7                              # warn when the key expires in this many days or fewer

_SALT_LEN  = 16
_NONCE_LEN = 12
_TAG_LEN   = 16                                        # AES-GCM tag, appended to the ciphertext
_ISO_DATE  = re.compile(r"\d{4}-\d{2}-\d{2}")          # strict: date.fromisoformat also takes "20261231" and week dates


# ══════════════════════════════════════════════════════════════════════════════
#  Internal helpers
# ══════════════════════════════════════════════════════════════════════════════

def _key_file():
    """Path of personal_key.enc — read from cfg at call time (follows a reload of garmin_config)."""
    import garmin_config as cfg
    return cfg.LOG_DIR / KEY_FILE_NAME


def _parse_expiry(expires) -> date | None:
    """
    None -> None; a date, a datetime (its date) or a "YYYY-MM-DD" text -> date.
    Anything else is a ValueError with a fixed text that does not quote the value.
    """
    if expires is None:
        return None
    if isinstance(expires, datetime):
        return expires.date()
    if isinstance(expires, date):
        return expires
    if isinstance(expires, str) and _ISO_DATE.fullmatch(expires):
        try:
            return date.fromisoformat(expires)
        except ValueError:
            pass
    raise ValueError("expires must be a date, a 'YYYY-MM-DD' text or None")


def _wcm_get() -> tuple[str | None, str | None]:
    """The AES secret from the Credential Manager: (secret, None), (None, None) when there is none, (None, text) on a read error."""
    try:
        import keyring
        return keyring.get_password(KEYRING_SERVICE, KEYRING_PERSONAL_USER) or None, None
    except Exception as e:
        return None, f"Windows Credential Manager could not be read ({type(e).__name__})"


def _encrypt(secret: str, plaintext: bytes) -> bytes:
    """salt (16) + nonce (12) + AES-256-GCM ciphertext; a new salt and a new nonce on every call."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt    = os.urandom(_SALT_LEN)
    aes_key = _security._derive_aes_key(secret, salt)
    nonce   = os.urandom(_NONCE_LEN)
    return salt + nonce + AESGCM(aes_key).encrypt(nonce, plaintext, None)


def _decrypt(secret: str, data: bytes) -> bytes:
    """Inverse of _encrypt; raises on a short, manipulated or wrongly keyed file."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if len(data) < _SALT_LEN + _NONCE_LEN + _TAG_LEN:
        raise ValueError("file too short")
    salt       = data[:_SALT_LEN]
    nonce      = data[_SALT_LEN:_SALT_LEN + _NONCE_LEN]
    ciphertext = data[_SALT_LEN + _NONCE_LEN:]
    return AESGCM(_security._derive_aes_key(secret, salt)).decrypt(nonce, ciphertext, None)


def _register(key: str) -> bool:
    """Registers the key with garmin_redact (lazy import). False: too short to register; raises if the registry is not available."""
    import garmin_redact
    return garmin_redact.register_secret(key, REDACT_LABEL)


def _read_payload() -> tuple[dict | None, str | None]:
    """
    Reads and decrypts the file. Returns ({"key": str, "expires": date | None}, None) on success,
    (None, None) when no key is stored (the file is not there) and (None, text) on any failure.
    The text is fixed text plus the name of an exception type, never an exception message.
    """
    try:
        path = _key_file()
        if not path.exists():
            return None, None
        data = path.read_bytes()
    except Exception as e:
        return None, f"Personal API key file could not be read ({type(e).__name__})"

    secret, wcm_error = _wcm_get()
    if wcm_error is not None:
        return None, wcm_error
    if secret is None:
        return None, "Personal API key file exists, but its AES key is missing in the Windows Credential Manager"

    try:
        plaintext = _decrypt(secret, data)
    except Exception as e:   # InvalidTag (wrong secret, manipulated file) and a short file alike
        return None, f"Personal API key file could not be decrypted ({type(e).__name__})"

    try:
        obj = json.loads(plaintext.decode("utf-8"))
        key = obj["key"]
        if not isinstance(key, str) or not key:
            raise ValueError("no key")
        expires = _parse_expiry(obj.get("expires"))
    except Exception as e:
        return None, f"Personal API key file content is not valid ({type(e).__name__})"
    return {"key": key, "expires": expires}, None


# ══════════════════════════════════════════════════════════════════════════════
#  Public API — key
# ══════════════════════════════════════════════════════════════════════════════

def get_key_status() -> tuple[str | None, str | None]:
    """
    Reads the stored key. Returns (key, None) on success (the key is registered with garmin_redact
    on the way), (None, None) when no key is stored (the file is missing) and (None, text) on a
    failure: Credential Manager unreadable, AES key missing or wrong, file manipulated or
    unreadable, broken content. The text never contains the key. Sole implementation of the read —
    load_key() below is a thin wrapper.
    """
    payload, error = _read_payload()
    if payload is None:
        return None, error
    try:
        _register(payload["key"])
    except Exception as e:
        # No key is handed out that cannot be kept out of the log.
        return None, f"Personal API key could not be registered for redaction ({type(e).__name__})"
    return payload["key"], None


def load_key() -> str | None:
    """The stored key, or None (nothing stored, or an error — the error is logged without any key content)."""
    key, error = get_key_status()
    if error is not None:
        log.error(f"  Personal API key could not be loaded: {error}")
    return key


def has_key() -> bool:
    """True when a key is stored and can be read."""
    return get_key_status()[0] is not None


def key_info() -> tuple[dict | None, str | None]:
    """
    The state of the stored key and its expiry date in ONE read, without the key. Returns
    ({"expires": date | None}, None) when a key is stored and readable, (None, None) when none is stored (the file is
    missing) and (None, text) on any failure: the same fixed texts as get_key_status() (fixed text plus the name of an
    exception type, never a message). The key never leaves this function: the result is built from payload["expires"]
    alone, nothing is logged or written, and nothing is registered with garmin_redact (nothing here hands out a key).
    Unlike get_expiry(), a failed read is an error text and not "no date".
    """
    payload, error = _read_payload()
    if payload is None:
        return None, error
    return {"expires": payload["expires"]}, None


def store_key(key, expires=None) -> bool:
    """
    Encrypts the key (trimmed) and the optional expiry date (a date, a "YYYY-MM-DD" text or None)
    into personal_key.enc. Returns True on success. An empty key is refused (False, error line).
    A wrong expiry format raises ValueError (fixed text, without the value).

    Order: the existing AES secret in the Credential Manager is reused (never replaced); only
    when there is none, one is created in memory. Then the file is encrypted and written
    atomically, and only then — for a new secret — the Credential Manager entry is set; if that
    fails, the file just written is removed again and False is returned. After a success the key
    is registered with garmin_redact. There is no fallback to plaintext.
    """
    expiry = _parse_expiry(expires)
    if not isinstance(key, str) or not key.strip():
        log.error("  Personal API key not stored — the key is empty")
        return False
    key = key.strip()

    secret, wcm_error = _wcm_get()
    if wcm_error is not None:
        # Whether a secret exists is unknown: do not risk making an existing file unreadable.
        log.error(f"  Personal API key not stored — {wcm_error}")
        return False
    new_secret = secret is None
    if new_secret:
        secret = os.urandom(32).hex()

    payload = json.dumps({"key": key, "expires": expiry.isoformat() if expiry is not None else None})
    path = _key_file()
    try:
        blob = _encrypt(secret, payload.encode("utf-8"))
        aio.write_atomic(path, blob, fsync=aio.FSYNC_SOFT, attempts=aio.REPLACE_ATTEMPTS)
    except Exception as e:
        log.error(f"  Personal API key not stored — encryption or write failed ({type(e).__name__})")
        return False

    if new_secret:
        try:
            import keyring
            keyring.set_password(KEYRING_SERVICE, KEYRING_PERSONAL_USER, secret)
        except Exception as e:
            aio.remove_quietly(path)   # a file whose AES key is lost would only be unreadable
            log.error(f"  Personal API key not stored — AES key could not be saved in the "
                      f"Windows Credential Manager ({type(e).__name__})")
            return False

    log.info("  ✓ Personal API key encrypted and stored")
    try:
        if not _register(key):
            log.warning("  Personal API key is shorter than 8 characters — it cannot be masked in log output")
    except Exception as e:
        log.error(f"  Personal API key could not be registered for redaction ({type(e).__name__})")
    return True


def clear_key() -> bool:
    """
    Removes personal_key.enc and the AES secret from the Credential Manager. "Not there" counts as
    success. Returns False if a step failed (logged, without key content). The AES secret is read first: if
    the Credential Manager cannot be read, nothing is removed (a key file without its secret would stay behind
    as an unreadable orphan, and the secret would stay behind as the other half).
    """
    ok = True

    secret, wcm_error = _wcm_get()
    if wcm_error is not None:
        log.error(f"  Personal API key AES key could not be removed — {wcm_error}")
        return False

    try:
        _key_file().unlink(missing_ok=True)
    except Exception as e:
        log.error(f"  Personal API key file could not be removed ({type(e).__name__})")
        ok = False

    if secret is not None:
        try:
            import keyring
            keyring.delete_password(KEYRING_SERVICE, KEYRING_PERSONAL_USER)
        except Exception as e:
            log.error(f"  Personal API key AES key could not be removed from the "
                      f"Windows Credential Manager ({type(e).__name__})")
            ok = False

    if ok:
        log.info("  Personal API key removed")
    return ok


# ══════════════════════════════════════════════════════════════════════════════
#  Public API — expiry
# ══════════════════════════════════════════════════════════════════════════════

def get_expiry() -> date | None:
    """The stored expiry date, or None (no date stored, no key, or a file that cannot be read)."""
    payload, _ = _read_payload()
    return payload["expires"] if payload is not None else None


def days_until_expiry(today: date | None = None) -> int | None:
    """Days from `today` (default: today) to the expiry date; negative once it has passed. None without a date or key."""
    expiry = get_expiry()
    if expiry is None:
        return None
    return (expiry - (today or date.today())).days


def expiry_warning(today: date | None = None) -> bool:
    """True when the key expires in EXPIRY_WARNING_DAYS days or fewer, or has expired. False without a date or key."""
    days = days_until_expiry(today)
    return days is not None and days <= EXPIRY_WARNING_DAYS
