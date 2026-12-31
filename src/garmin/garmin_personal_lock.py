#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin/garmin_personal_lock.py

The lock against two runs at once that write the Personal store (v1.7.9.7, block P6c-1). Leaf: standard library only
(msvcrt is imported inside the function), no import of garmin_config -- the caller passes the path of the lock file.
run_personal() and the commit of the Force-Refetch (garmin_personal_force) take it (block P6c-2).
A third user, on a file of its own: the cache sync (clients/mcp_update, sqlite/mcp_sync.lock). Other than the Personal
run it goes on without the lock when the state is "unavailable" (see that module).

try_lock(path) -> PersonalLock. The lock object has a state:
  "held"         this process holds the lock; release() (or the end of the process) frees it
  "busy"         another handle holds it (another run, in this process or in another one); nothing was changed
  "unavailable"  no lock could be taken for another reason (the folder is missing, no access, not Windows, no msvcrt);
                 a permanent condition, not a wait. The caller must not run: "no lock" means "do not run", like "busy".
  "released"     the lock was held and has been released (bool() is False again)
bool(lock) is True only for "held". A caller reads `if not lock:` and then the state for the message.

How it works. The file is opened (created if it is missing; empty, never written) and ONE byte is locked with
msvcrt.locking(LK_NBLCK). The byte lies far behind the end of the empty file (_LOCK_OFFSET), so nobody who reads, copies or
scans the file (a backup, a virus scanner) touches the locked range. The operating system frees a byte lock when the
handle is closed or the process ends -- also when it is killed (the release after a kill is the system's work and can take
a moment). So there is no PID in the file and no stale lock to take over: the race that a "write my PID" scheme has
(two processes both judge the old lock dead) cannot happen. A second handle in the same process is refused like
another process (the tests measure it). The lock is not inherited by child processes (os.open handles are not inheritable).

The file is never deleted: deleting a lock file that somebody else may just have opened is itself a race. While it is held
it cannot be deleted or renamed (measured by the tests).

No waiting: a busy lock returns at once; the caller (timer, daily run, dialog) tries again later or tells the user.
The module creates the lock file and nothing else: not the folder of the file (a missing folder is "unavailable"),
no content, no log. The folder and the place of the file are decided by the caller (garmin_personal_writer.lock_path()).

Windows only (the program and the CI run on Windows; a POSIX branch could not be tested here and is not built): on any
other system the state is "unavailable".

Never raises for the system (every OSError becomes "busy" or "unavailable"; the ValueError that os.open raises for a path
with an embedded NUL character is "unavailable", too); only a wrong argument type is a ValueError with fixed text (a
programming error). Only the lock violation of msvcrt.locking (errno EACCES, or EDEADLK for a waiting lock) is "busy";
every other error of os.open, os.lseek or msvcrt.locking is "unavailable", so a permanent fault does not look like a
short wait.
"""

import errno
import os
import sys

LOCK_STATES = ("held", "busy", "unavailable", "released")

# The locked byte: far behind the end of the empty file, so no read of the file (size 0) overlaps it.
_LOCK_OFFSET = 1 << 40

_TXT_PATH = "try_lock needs the path of the lock file as a non-empty text or path"


class PersonalLock:
    """The result of try_lock(): `state`, bool(), release() and use as a context manager (`with try_lock(p) as lock:`)."""

    _fd = None                          # also for an object whose __init__ did not run: release() and __del__ stay quiet

    def __init__(self, state, fd=None):
        self.state = state
        self._fd = fd

    def __bool__(self):
        return self.state == "held"

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False

    def __del__(self):
        # A lock object dropped without release() must not keep the lock for the rest of the process (the app runs
        # the collector in its own process, but a leaked handle there would show "busy" until the next start).
        self.release()

    def release(self):
        """Frees the lock. May be called any number of times; never raises. The handle number is forgotten at once, so
        a second call cannot close a different handle that got the same number."""
        fd, self._fd = self._fd, None
        if fd is None:
            return
        self.state = "released"
        try:
            import msvcrt
            os.lseek(fd, _LOCK_OFFSET, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        except (OSError, ImportError):
            pass                        # closing the handle below frees the byte anyway (ImportError: the interpreter is ending)
        try:
            os.close(fd)
        except OSError:
            pass                        # nothing left to free


def try_lock(path) -> PersonalLock:
    """Tries to take the lock at once (see the module docstring). Never waits, never raises for the system."""
    if isinstance(path, os.PathLike):
        path = os.fspath(path)
    if not isinstance(path, str) or not path:
        raise ValueError(_TXT_PATH)
    if sys.platform != "win32":
        return PersonalLock("unavailable")
    try:
        import msvcrt
    except ImportError:
        return PersonalLock("unavailable")
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_BINARY)
    except (OSError, ValueError):       # ValueError: a path with an embedded NUL character (the type was checked above)
        return PersonalLock("unavailable")
    held = False
    try:
        os.lseek(fd, _LOCK_OFFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        held = True
    except OSError as e:
        state = "busy" if e.errno in (errno.EACCES, errno.EDEADLK) else "unavailable"
    finally:
        if not held:                    # also when something other than an OSError ends the try (a Ctrl+C): no open handle is left
            try:
                os.close(fd)
            except OSError:
                pass                    # the handle is gone with the process at the latest
    return PersonalLock("held", fd) if held else PersonalLock(state)
