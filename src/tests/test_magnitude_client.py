#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
tests/test_magnitude_client.py
Garmin Local Archive — Magnitude connector (v1.7.9.13)

Run with:
    pytest tests/test_magnitude_client.py -v

No Magnitude needed: HTTP and CLI are mocked. The response shapes follow
what Magnitude 0.3.60 answered on 2027-01-01.
"""

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT / "clients"))

import magnitude_client as mg
import mcp_tool_chat

_MODEL = "hf:org/repo/Model-Q8.gguf"


@pytest.fixture(autouse=True)
def _model_is_installed(monkeypatch):
    monkeypatch.setattr(mg, "_installed", {_MODEL})


def _response(status=200, body=None, lines=None, text=""):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = body
    resp.text = text or json.dumps(body)
    resp.iter_lines.return_value = lines or []
    return resp


def _answer(message, model=_MODEL):
    return _response(body={"model": model, "choices": [{"index": 0, "message": message}]})


def _sse(delta, model=_MODEL):
    chunk = {"model": model, "choices": [{"index": 0, "delta": delta}]}
    return b"data: " + json.dumps(chunk).encode("utf-8")


def _cli(models=None, code=0, stdout=None, stderr=""):
    proc = MagicMock()
    proc.returncode = code
    proc.stdout = stdout if stdout is not None else json.dumps({"models": models or []})
    proc.stderr = stderr
    return proc


def _entry(model_id, state):
    return {"modelId": model_id, "acquisitionState": {"_tag": state}}


# ── Model list ────────────────────────────────────────────────────────────────

class TestListModels:

    def _list(self, proc):
        with patch.object(mg, "_executable", return_value="magnitude"), \
             patch.object(mg.subprocess, "run", return_value=proc) as run:
            return mg.list_models(), run

    def test_only_installed_models(self):
        models, run = self._list(_cli([
            _entry("a", "Installed"), _entry("b", "NotInstalled"),
            _entry("c", "External"), _entry("d", "Downloading"),
            {"modelId": "remote-endpoint-model"},          # no local files at all
            _entry("e", "UpdateAvailable"),
        ]))
        assert models == ["a", "c", "e"]
        assert run.call_args[0][0] == ["magnitude", "models", "list", "--json"]

    def test_never_asks_the_http_api(self):
        with patch.object(mg.requests, "get") as get:
            self._list(_cli([_entry("a", "Installed")]))
        get.assert_not_called()

    def test_empty_is_not_an_error(self):
        assert self._list(_cli([]))[0] == []

    def test_service_not_running_carries_the_cli_message(self):
        proc = _cli(code=1, stdout=json.dumps({"error": {
            "message": "No Magnitude service is running.", "code": "no_service_running"}}))
        with pytest.raises(mg.MagnitudeUnreachable, match="No Magnitude service"):
            self._list(proc)

    def test_unreadable_output_raises(self):
        with pytest.raises(mg.MagnitudeUnreachable, match="something broke"):
            self._list(_cli(stdout="", code=0, stderr="something broke"))

    def test_not_installed(self):
        with patch.object(mg, "_executable", return_value=None), \
             pytest.raises(mg.MagnitudeUnreachable, match="not installed"):
            mg.list_models()

    def test_cli_timeout(self):
        with patch.object(mg, "_executable", return_value="magnitude"), \
             patch.object(mg.subprocess, "run",
                          side_effect=mg.subprocess.TimeoutExpired("magnitude", 60)), \
             pytest.raises(mg.MagnitudeUnreachable):
            mg.list_models()

    def test_executable_found_in_default_folder(self, tmp_path, monkeypatch):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        calls = []

        def which(name, path=None):
            calls.append(path)
            return None if path is None else str(Path(path) / "magnitude.exe")

        monkeypatch.setattr(mg.shutil, "which", which)
        assert mg._executable() == str(tmp_path / "Programs" / "Magnitude CLI" / "magnitude.exe")
        assert calls[0] is None


# ── Readable names ────────────────────────────────────────────────────────────

class TestLabels:

    def _labels(self, entries):
        with patch.object(mg, "_executable", return_value="magnitude"), \
             patch.object(mg.subprocess, "run", return_value=_cli(entries)):
            return [mg.label(m) for m in mg.list_models()]

    def test_name_and_variant_as_magnitude_shows_them(self):
        entry = _entry("hf:o/r/x.gguf", "Installed")
        entry["presentation"] = {"displayName": "Qwen3.5 4B", "variantLabel": "Q4"}
        assert self._labels([entry]) == ["Qwen3.5 4B · Q4"]

    def test_file_name_without_a_presentation(self):
        assert self._labels([_entry("hf:o/r/Small-Q8.gguf", "Installed")]) == ["Small-Q8"]

    def test_equal_names_stay_apart(self):
        entries = [_entry("hf:o/r/a.gguf", "Installed"), _entry("hf:o/r/b.gguf", "Installed")]
        for entry in entries:
            entry["presentation"] = {"displayName": "Same"}
        assert self._labels(entries) == ["Same (a)", "Same (b)"]

    def test_unknown_id_stays_the_id(self):
        assert mg.label("never-listed") == "never-listed"


# ── Reachability ──────────────────────────────────────────────────────────────

class TestReachable:

    def test_answering_service(self):
        with patch.object(mg.requests, "get", return_value=_response()):
            assert mg.is_reachable() is True

    def test_no_service(self):
        with patch.object(mg.requests, "get", side_effect=requests.exceptions.ConnectionError()):
            assert mg.is_reachable() is False

    def test_local_address_only(self):
        assert mg.MAGNITUDE_URL.startswith("http://127.0.0.1:")


# ── Streaming chat ────────────────────────────────────────────────────────────

class TestChatStream:

    def _run(self, resp):
        with patch.object(mg.requests, "post", return_value=resp) as post:
            return list(mg.chat_stream(_MODEL, [{"role": "user", "content": "hi"}])), post

    def test_yields_content_only(self):
        resp = _response(lines=[
            _sse({"role": "assistant", "content": None}), b"",
            _sse({"reasoning_content": "thinking"}),
            _sse({"content": "Grü"}), _sse({"content": "ße"}),
            b"data: [DONE]"])
        chunks, post = self._run(resp)
        assert chunks == ["Grü", "ße"]
        assert post.call_args.kwargs["json"]["stream"] is True
        resp.close.assert_called_once()

    def test_cut_off_stream_raises(self):
        with pytest.raises(mg.MagnitudeError, match="before the answer was complete"):
            self._run(_response(lines=[_sse({"content": "half"})]))

    def test_other_model_raises_before_any_text(self):
        resp = _response(lines=[_sse({"content": "x"}, model="other"), b"data: [DONE]"])
        with pytest.raises(mg.MagnitudeModelNotFound, match="other"):
            self._run(resp)

    def test_error_inside_the_stream(self):
        resp = _response(lines=[b'data: {"error": {"message": "engine died"}}'])
        with pytest.raises(mg.MagnitudeError, match="engine died"):
            self._run(resp)

    def test_unreadable_line(self):
        with pytest.raises(mg.MagnitudeError, match="unreadable"):
            self._run(_response(lines=[b"data: {nope"]))

    def test_connection_lost(self):
        resp = _response()
        resp.iter_lines.side_effect = requests.exceptions.ChunkedEncodingError("gone")
        with pytest.raises(mg.MagnitudeError, match="lost"):
            self._run(resp)


# ── Errors of the request ─────────────────────────────────────────────────────

class TestRequestErrors:

    def _call(self, **post):
        with patch.object(mg.requests, "post", **post):
            mg.chat_with_tools(_MODEL, [], [])

    def test_timeout(self):
        with pytest.raises(mg.MagnitudeTimeout):
            self._call(side_effect=requests.exceptions.Timeout())

    def test_unreachable(self):
        with pytest.raises(mg.MagnitudeUnreachable):
            self._call(side_effect=requests.exceptions.ConnectionError())

    def test_context_limit(self):
        body = {"error": {"message": "prompt is too long", "code": "context_length_exceeded"}}
        with pytest.raises(mg.MagnitudeContextLimitExceeded, match="too long"):
            self._call(return_value=_response(400, body))

    def test_model_not_found(self):
        with pytest.raises(mg.MagnitudeModelNotFound):
            self._call(return_value=_response(404, {"error": {"message": "no"}}))

    def test_other_status(self):
        with pytest.raises(mg.MagnitudeError, match="500"):
            self._call(return_value=_response(500, None, text="boom"))

    def test_other_model_answers(self):
        with pytest.raises(mg.MagnitudeModelNotFound):
            self._call(return_value=_answer({"content": "hi"}, model="other"))

    def test_answer_without_choices(self):
        with pytest.raises(mg.MagnitudeError, match="unreadable"):
            self._call(return_value=_response(body={"model": _MODEL, "choices": []}))

    def test_all_errors_share_the_base(self):
        for cls in (mg.MagnitudeUnreachable, mg.MagnitudeTimeout,
                    mg.MagnitudeModelNotFound, mg.MagnitudeContextLimitExceeded):
            assert issubclass(cls, mg.MagnitudeError)


# ── What must not happen (audit 2027-01-01) ──────────────────────────────────

class TestGuards:

    def test_nothing_is_sent_for_a_model_that_is_not_installed(self):
        for model in ("qwen3:14b", ""):
            with patch.object(mg, "list_models", return_value=[_MODEL]), \
                 patch.object(mg.requests, "post") as post:
                with pytest.raises(mg.MagnitudeModelNotFound, match="Nothing was sent"):
                    mg.chat_with_tools(model, [{"role": "user", "content": "health"}], [])
                with pytest.raises(mg.MagnitudeModelNotFound):
                    list(mg.chat_stream(model, []))
            post.assert_not_called()

    def test_unknown_list_is_read_once_before_sending(self, monkeypatch):
        monkeypatch.setattr(mg, "_installed", set())
        proc = _cli([_entry(_MODEL, "Installed")])
        with patch.object(mg, "_executable", return_value="magnitude"), \
             patch.object(mg.subprocess, "run", return_value=proc) as run, \
             patch.object(mg.requests, "post", return_value=_answer({"content": "ok"})):
            mg.chat_with_tools(_MODEL, [], [])
            mg.chat_with_tools(_MODEL, [], [])
        assert run.call_count == 1

    def test_requests_bypass_a_proxy(self):
        with patch.object(mg.requests, "post", return_value=_answer({"content": "ok"})) as post, \
             patch.object(mg.requests, "get", return_value=_response()) as get:
            mg.chat_with_tools(_MODEL, [], [])
            mg.is_reachable()
        assert post.call_args.kwargs["proxies"] == {"http": None, "https": None, "all": None}
        assert get.call_args.kwargs["proxies"] == {"http": None, "https": None, "all": None}

    def test_proxy_setting_really_removes_the_environment_proxy(self, monkeypatch):
        monkeypatch.delenv("NO_PROXY", raising=False)
        for variable in ("HTTP_PROXY", "ALL_PROXY"):
            with monkeypatch.context() as env:
                env.setenv(variable, "http://proxy.invalid:1")
                merged = requests.Session().merge_environment_settings(
                    mg.MAGNITUDE_URL, dict(mg._NO_PROXY), None, None, None)
                assert not requests.utils.select_proxy(mg.MAGNITUDE_URL, merged["proxies"])

    def test_cut_off_answer_raises(self):
        chunk = json.dumps({"model": _MODEL, "choices": [
            {"delta": {}, "finish_reason": "length"}]}).encode()
        resp = _response(lines=[_sse({"content": "half"}), b"data: " + chunk, b"data: [DONE]"])
        seen = []
        with patch.object(mg.requests, "post", return_value=resp):
            with pytest.raises(mg.MagnitudeError, match="cut off"):
                for part in mg.chat_stream(_MODEL, []):
                    seen.append(part)
        assert seen == ["half"]
        body = {"model": _MODEL, "choices": [
            {"message": {"content": "half"}, "finish_reason": "length"}]}
        with patch.object(mg.requests, "post", return_value=_response(body=body)):
            with pytest.raises(mg.MagnitudeError, match="cut off"):
                mg.chat_with_tools(_MODEL, [], [])

    def test_unreadable_model_list(self):
        for stdout in ('{"models": null}', '{"models": ["x"]}'):
            with patch.object(mg, "_executable", return_value="magnitude"), \
                 patch.object(mg.subprocess, "run", return_value=_cli(stdout=stdout)):
                with pytest.raises(mg.MagnitudeUnreachable, match="unreadable"):
                    mg.list_models()


# ── Tool calls and history ────────────────────────────────────────────────────

class TestTools:

    def test_answer_in_ollama_shape(self):
        resp = _answer({"content": None, "tool_calls": [
            {"id": "c1", "type": "function",
             "function": {"name": "q", "arguments": '{"field": "steps"}'}}]})
        with patch.object(mg.requests, "post", return_value=resp) as post:
            msg = mg.chat_with_tools(_MODEL, [], [{"type": "function"}])
        assert msg == {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "function": {"name": "q", "arguments": {"field": "steps"}}}]}
        assert post.call_args.kwargs["json"]["tools"] == [{"type": "function"}]

    def test_broken_arguments_stay_text(self):
        resp = _answer({"content": "", "tool_calls": [
            {"id": "c1", "function": {"name": "q", "arguments": "{oops"}}]})
        with patch.object(mg.requests, "post", return_value=resp):
            msg = mg.chat_with_tools(_MODEL, [], [])
        assert msg["tool_calls"][0]["function"]["arguments"] == "{oops"

    def test_history_translation(self):
        history = [
            {"role": "system", "content": "s"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "a", "arguments": {"x": 1}}},     # no id (text fallback)
                {"id": "c2", "function": {"name": "b", "arguments": "{}"}}]},
            {"role": "tool", "content": "r1", "tool_call_id": None},
            {"role": "tool", "content": "r2", "tool_call_id": "c2"},
        ]
        before = json.dumps(history)
        out = mg._to_openai_messages(history)
        first, second = out[1]["tool_calls"]
        assert first["function"]["arguments"] == '{"x": 1}'
        assert out[2]["tool_call_id"] == first["id"]
        assert out[3]["tool_call_id"] == second["id"] == "c2"
        assert json.dumps(history) == before

    def test_full_turn_through_converse(self):
        call = _answer({"content": "", "tool_calls": [
            {"id": "c1", "function": {"name": "q", "arguments": '{"field": "steps"}'}}]})
        final = _answer({"content": "8000 steps."})
        with patch.object(mg.requests, "post", side_effect=[call, final]) as post, \
             patch.object(mcp_tool_chat, "mc") as mc, \
             patch.object(mcp_tool_chat.oc, "chat_with_tools") as ollama:
            mc.list_tools.return_value = [{"name": "q", "description": "d", "inputSchema": {}}]
            mc.call_tool.return_value = "steps: 8000"
            result = mcp_tool_chat.converse(_MODEL, [{"role": "user", "content": "steps?"}],
                                            client=mg)
        assert result["content"] == "8000 steps."
        assert mc.call_tool.call_args[0] == ("q", {"field": "steps"})
        ollama.assert_not_called()
        sent = post.call_args_list[1].kwargs["json"]["messages"]
        assert sent[-1] == {"role": "tool", "content": "steps: 8000", "tool_call_id": "c1"}
        assert sent[-2]["tool_calls"][0]["function"]["arguments"] == '{"field": "steps"}'
