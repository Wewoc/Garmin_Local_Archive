#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
clients/magnitude_client.py
Garmin Local Archive — Magnitude Chat Client (v1.7.9.13)

Leaf-Node. Wraps local inference with Magnitude for the In-App Chat Panel
(app/panel_chat.py), with the same function names and return shapes as
clients/ollama_client.py, so the panel and clients/mcp_tool_chat.py can
use either one. Chat runs over Magnitude's OpenAI-compatible API, the
list of models comes from the Magnitude CLI. Loading needs no own call:
Magnitude loads a model with the first request for it (the first answer
takes that much longer). This module never starts, stops or configures
Magnitude.

Three checks exist because of how Magnitude behaves (observed 2027-01-01,
version 0.3.60):

- Magnitude can be configured with remote OpenAI-compatible endpoints
  ("custom endpoints"). "Local model" must mean local: list_models()
  only returns models that are installed on this computer, never what
  the HTTP API lists.
- A request naming an unknown model id is not rejected. Magnitude answers
  it with whatever model is loaded. Every answer is therefore checked
  against the requested id — and, because that check only comes after the
  history has been sent, nothing is sent for an id that list_models() does
  not know.
- An answer that hits the model's length limit ends normally, only marked
  finish_reason "length". It raises instead of passing as complete.

The requests go to 127.0.0.1 and never through a proxy of the environment.

No project-internal imports — stdlib + requests only. Raises typed
exceptions on every known failure mode. Never logs, never touches Qt.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import requests

MAGNITUDE_URL = "http://127.0.0.1:10100/inference/v1"
MAGNITUDE_CLI = "magnitude"

# Includes loading the model on the first request, same ceiling as Ollama.
DEFAULT_TIMEOUT = 1200  # 20 minutes
PING_TIMEOUT    = 3.0
CLI_TIMEOUT     = 60.0
_NO_PROXY       = {"http": None, "https": None, "all": None}

# Ids of the last successful list_models(); _post() sends to no other.
_installed: set[str] = set()
# Readable names of the same models, for label().
_labels: dict[str, str] = {}

# acquisitionState._tag values of a model whose files are on this computer
# (same set as GLA-NeedfulThings/mcp_test, verified in its run 30).
_INSTALLED_STATES = {
    "Installed", "UpdateAvailable", "Updating", "UpdateFailed",
    "Optimizing", "OptimizationPending", "External",
}


class MagnitudeError(Exception):
    """Base class for all magnitude_client errors."""


class MagnitudeUnreachable(MagnitudeError):
    """Magnitude is not installed or its service is not running."""


class MagnitudeTimeout(MagnitudeError):
    """Request exceeded the timeout without a response."""


class MagnitudeModelNotFound(MagnitudeError):
    """The requested model did not answer."""


class MagnitudeContextLimitExceeded(MagnitudeError):
    """Magnitude rejected the request — context window exceeded."""


def _executable() -> str | None:
    """PATH first, then the default install folder: a program started
    before Magnitude was installed still has the old PATH."""
    found = shutil.which(MAGNITUDE_CLI)
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA", "")
    if not local:
        return None
    return shutil.which(MAGNITUDE_CLI,
                        path=str(Path(local) / "Programs" / "Magnitude CLI"))


def is_reachable(timeout: float = PING_TIMEOUT) -> bool:
    """True if the Magnitude service answers."""
    try:
        resp = requests.get(f"{MAGNITUDE_URL}/models", timeout=timeout,
                            proxies=_NO_PROXY)
        return resp.status_code == 200
    except requests.exceptions.RequestException:
        return False


def list_models(timeout: float = CLI_TIMEOUT) -> list[str]:
    """Ids of the models installed on this computer. An empty list is a
    valid result. Raises MagnitudeUnreachable if the CLI is missing, the
    service is not running or the output is not what the CLI documents."""
    executable = _executable()
    if executable is None:
        raise MagnitudeUnreachable("Magnitude is not installed (command 'magnitude' not found).")
    try:
        proc = subprocess.run(
            [executable, "models", "list", "--json"], capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=timeout,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise MagnitudeUnreachable(f"Magnitude command failed: {e}") from e

    try:
        data = json.loads(proc.stdout)
    except ValueError:
        data = None
    if proc.returncode != 0 or not isinstance(data, dict) or "models" not in data:
        detail = _error_message(data) or (proc.stderr or proc.stdout or "").strip()[:300]
        raise MagnitudeUnreachable(detail or f"Magnitude command ended with code {proc.returncode}")

    try:
        models = [
            m["modelId"] for m in data["models"]
            if m.get("modelId")
            and (m.get("acquisitionState") or {}).get("_tag") in _INSTALLED_STATES
        ]
    except (AttributeError, KeyError, TypeError) as e:
        raise MagnitudeUnreachable("Magnitude sent an unreadable model list.") from e
    _installed.clear()
    _installed.update(models)
    _labels.clear()
    _labels.update(_readable_names(data["models"], models))
    return models


def _readable_names(entries: list, models: list[str]) -> dict[str, str]:
    """Id -> the name Magnitude's own app shows (name and variant). Without
    one the file name; the file name is added where two names are equal."""
    shown = {e.get("modelId"): e.get("presentation") for e in entries}
    names = {}
    for model in models:
        file_name = model.rsplit("/", 1)[-1].removesuffix(".gguf")
        info = shown.get(model)
        info = info if isinstance(info, dict) else {}
        parts = [str(info[key]) for key in ("displayName", "variantLabel") if info.get(key)]
        names[model] = " · ".join(parts) if info.get("displayName") else file_name
    taken = list(names.values())
    for model, name in names.items():
        if taken.count(name) > 1:
            names[model] = f"{name} ({model.rsplit('/', 1)[-1].removesuffix('.gguf')})"
    return names


def label(model: str) -> str:
    """Readable name of a model from the last list_models(); else the id."""
    return _labels.get(model, model)


def _error_message(body) -> str:
    """{"error": {"message": ...}} — the error shape of API and CLI."""
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            return str(error.get("message", ""))
        if error:
            return str(error)
    return ""


def _post(payload: dict, timeout: float, stream: bool = False):
    """POST /chat/completions. Returns the response only if it is a success.
    Sends nothing for a model that is not installed on this computer."""
    model = payload["model"]
    if model not in _installed and model not in list_models():
        raise MagnitudeModelNotFound(
            f"'{model}' is not an installed Magnitude model. Nothing was sent — "
            "press Stop and Start again and pick a model from the list.")
    try:
        resp = requests.post(f"{MAGNITUDE_URL}/chat/completions", json=payload,
                             timeout=timeout, stream=stream, proxies=_NO_PROXY)
    except requests.exceptions.Timeout as e:
        raise MagnitudeTimeout(f"Request to '{model}' timed out after {timeout:.0f}s") from e
    except requests.exceptions.RequestException as e:
        raise MagnitudeUnreachable(f"Magnitude not reachable at {MAGNITUDE_URL}") from e

    if resp.status_code == 200:
        return resp

    try:
        body = resp.json()
    except ValueError:
        body = None
    message = _error_message(body) or resp.text[:300]
    code = body.get("error", {}).get("code") if isinstance(body, dict) \
        and isinstance(body.get("error"), dict) else None
    if code == "context_length_exceeded":
        raise MagnitudeContextLimitExceeded(message)
    if resp.status_code == 404:
        raise MagnitudeModelNotFound(f"Model not found: {model}")
    raise MagnitudeError(f"Magnitude HTTP error {resp.status_code}: {message}")


def _check_model(requested: str, answered) -> None:
    """See the module docstring: another model must not answer unnoticed."""
    if answered != requested:
        raise MagnitudeModelNotFound(
            f"Magnitude answered with '{answered}' instead of '{requested}'. "
            "Check that the model is installed, then press Start again.")


def _check_complete(finish_reason) -> None:
    if finish_reason == "length":
        raise MagnitudeError("The answer was cut off at the model's length limit.")


def _to_openai_messages(messages: list[dict]) -> list[dict]:
    """Translates the Ollama-shaped history (tool arguments as dict, tool
    results matched by order) into the OpenAI shape. The input is not
    changed."""
    converted = []
    pending_ids: list[str] = []
    for index, message in enumerate(messages):
        role = message["role"]
        content = message.get("content") or ""
        if role == "tool":
            own_id = message.get("tool_call_id")
            if own_id in pending_ids:
                pending_ids.remove(own_id)
            elif pending_ids:
                own_id = pending_ids.pop(0)
            converted.append({"role": "tool", "content": content,
                              "tool_call_id": own_id or f"call_{index}"})
            continue
        entry = {"role": role, "content": content}
        calls = message.get("tool_calls")
        if calls:
            entry["tool_calls"] = []
            for number, call in enumerate(calls):
                fn = call.get("function", {})
                arguments = fn.get("arguments", {})
                call_id = call.get("id") or f"call_{index}_{number}"
                pending_ids.append(call_id)
                entry["tool_calls"].append({
                    "id": call_id, "type": "function",
                    "function": {
                        "name": fn.get("name", ""),
                        "arguments": arguments if isinstance(arguments, str)
                        else json.dumps(arguments),
                    },
                })
        converted.append(entry)
    return converted


def chat_stream(model: str, messages: list[dict], timeout: float = DEFAULT_TIMEOUT):
    """Streaming chat without tools. Generator: yields the answer's text
    fragments, same contract as ollama_client.chat_stream(). A stream that
    ends without its "[DONE]" line raises, so a cut-off answer is never
    taken for a complete one. The model's reasoning text is not part of the
    answer."""
    resp = _post({"model": model, "messages": _to_openai_messages(messages),
                  "stream": True}, timeout, stream=True)
    done = False
    try:
        for line in resp.iter_lines():
            if not line.startswith(b"data:"):
                continue
            data = line[len(b"data:"):].strip()
            if data == b"[DONE]":
                done = True
                break
            try:
                chunk = json.loads(data)
            except ValueError as e:
                raise MagnitudeError("Magnitude sent an unreadable stream line.") from e
            if chunk.get("error"):
                raise MagnitudeError(_error_message(chunk))
            _check_model(model, chunk.get("model"))
            for choice in chunk.get("choices", []):
                content = (choice.get("delta") or {}).get("content")
                if content:
                    yield content
                _check_complete(choice.get("finish_reason"))
    except requests.exceptions.RequestException as e:
        raise MagnitudeError(f"Streaming connection lost: {e}") from e
    finally:
        resp.close()
    if not done:
        raise MagnitudeError("Streaming connection ended before the answer was complete.")


def chat_with_tools(model: str, messages: list[dict], tools: list[dict],
                    timeout: float = DEFAULT_TIMEOUT) -> dict:
    """One non-streaming call with tools. Returns the assistant message in
    Ollama's shape ({"role", "content", "tool_calls"} with arguments as
    dict), which is what clients/mcp_tool_chat.converse() works with."""
    resp = _post({"model": model, "messages": _to_openai_messages(messages),
                  "tools": tools, "stream": False}, timeout)
    try:
        data = resp.json()
        message = data["choices"][0]["message"]
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise MagnitudeError("Magnitude sent an unreadable answer.") from e
    _check_model(model, data.get("model"))
    _check_complete(data["choices"][0].get("finish_reason"))

    result = {"role": "assistant", "content": message.get("content") or ""}
    tool_calls = []
    for call in message.get("tool_calls") or []:
        fn = call.get("function", {})
        arguments = fn.get("arguments") or "{}"
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                pass  # stays text; the MCP server rejects it and the model sees why
        tool_calls.append({"id": call.get("id"),
                           "function": {"name": fn.get("name", ""), "arguments": arguments}})
    if tool_calls:
        result["tool_calls"] = tool_calls
    return result
