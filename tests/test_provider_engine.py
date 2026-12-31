"""Universal provider engine: OpenAI-compatible and Anthropic Messages adapters, the provider transport, role routing,
settings and the Settings API, all against local mock servers on 127.0.0.1.

Self-contained: no benchmark archive, no private data, no real provider, no paid inference, no network beyond this
computer's loopback interface. Each mock server speaks the real wire protocol (HTTP/1.1, JSON, server-sent events), so
these tests exercise the actual HTTP client, stream parser, cancellation and redirect handling.
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import dataclasses
import json
import os
from pathlib import Path
import socket
import sqlite3
import tempfile
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import unittest
from unittest import mock

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.kde_keyring import MemoryKeyringBackend
from backend.orchestrator_api import OrchestratorRuntime, create_orchestrator_router
from backend.orchestrator_launcher import auto_enroll_first_launch_device
from backend.orchestrator_security import b64url_encode, build_browser_enroll_transcript, build_step_up_transcript
from backend.orchestrator_server import LauncherIpcServer
from integration.chat_build import unknown_costs
from integration import runtime_config as rc
from integration.live_floodgate_transport import (
    FloodgateTransportError,
    LiabilityBlockedTransportError,
    check_preflight_destinations,
    fetch_and_verify_live_floodgate_preflight,
)
from integration.live_project_auth import (
    TrustedLocalOperatorBoundary,
    ensure_owner_standing_project_policy,
    sync_grants_from_active_project_policy,
)
from integration.project_store import ProjectStateStore
from integration.live_floodgate_transport import check_live_answer, validate_live_model_output
from integration.provider_adapters import AdapterRefused, AnthropicMessagesAdapter, OpenAIChatAdapter, ProviderCallResult, iter_sse_events
from integration.provider_transport import ProviderTransportError, ProviderWorkflowTransport, RoleRoutedTransport

KEY = "sk-mock-provider-key-0123456789abcdef"  # a fake key for the mock servers only
OTHER_KEY = "sk-mock-other-key-fedcba9876543210"
NO_ARCHIVE = mock.patch.object(rc, "_legacy_frozen_config", return_value=None)  # behave as the public source tree


# ---------------------------------------------------------------------------------------------------- mock provider


class MockProvider:
    """One HTTP server that answers like an OpenAI-compatible service (under /v1) and like Anthropic's Messages API.

    `mode` picks the behaviour of the next requests: ok, slow, truncated, redirect, http401, http429, http500, http400,
    reasoning, cost, zero_usage, hang, empty. Every request is recorded (method, path, headers, body).
    """

    def __init__(self, *, require_key: Optional[str] = None) -> None:
        self.require_key = require_key
        self.mode = "ok"
        self.reply = "Hello from the mock provider."
        self.redirect_to = ""
        self.requests: List[Dict[str, Any]] = []
        self.lock = threading.Lock()
        self.client_gone = threading.Event()
        self.models = [{"id": "mock-small", "object": "model", "owned_by": "mock"},
                       {"id": "mock-large", "object": "model", "owned_by": "mock",
                        "pricing": {"prompt": "0.0000005", "completion": "0.0000015"}, "context_length": 32768}]
        provider = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a: Any) -> None:
                return

            def _record(self, body: Any) -> None:
                with provider.lock:
                    provider.requests.append({"method": self.command, "path": self.path,
                                              "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})

            def _send_json(self, status: int, doc: Any, extra: Optional[Dict[str, str]] = None) -> None:
                raw = json.dumps(doc).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("x-request-id", "req_mock_1")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)

            def _authorized(self, anthropic: bool) -> bool:
                if provider.require_key is None:
                    return True
                got = self.headers.get("x-api-key") if anthropic else (self.headers.get("authorization") or "")[7:]
                return got == provider.require_key

            def do_GET(self) -> None:
                self._record(None)
                anthropic = "anthropic-version" in {k.lower() for k in self.headers.keys()}
                if not self._authorized(anthropic):
                    return self._send_json(401, {"error": {"message": "invalid key"}})
                if provider.mode == "redirect":
                    return self._send_json(307, {}, {"Location": provider.redirect_to + self.path})
                if self.path.startswith("/v1/models"):
                    if anthropic:
                        return self._send_json(200, {"data": [{"type": "model", "id": "claude-mock-1",
                                                               "display_name": "Claude Mock 1"}], "has_more": False})
                    return self._send_json(200, {"object": "list", "data": provider.models})
                self._send_json(404, {"error": {"message": "not found"}})

            def do_POST(self) -> None:
                length = int(self.headers.get("content-length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}")
                self._record(body)
                anthropic = self.path == "/v1/messages"
                if not self._authorized(anthropic):
                    # a careless provider that echoes what it was sent: the key must still never reach a log
                    return self._send_json(401, {"error": {"message": f"invalid key {self.headers.get('authorization')}"}})
                mode = provider.mode
                if mode == "redirect":
                    return self._send_json(307, {}, {"Location": provider.redirect_to + self.path})
                if mode.startswith("http"):
                    code = int(mode[4:])
                    return self._send_json(code, {"error": {"message": f"mock status {code}"}})
                if not body.get("stream"):
                    return self._complete(body, anthropic)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.send_header("x-request-id", "req_mock_stream")
                self.end_headers()
                try:
                    (self._stream_anthropic if anthropic else self._stream_openai)(body, mode)
                except ConnectionError:  # broken pipe, reset, or on Windows usually "aborted" (WinError 10053)
                    provider.client_gone.set()
                self.close_connection = True

            def _ev(self, data: Any, event: Optional[str] = None) -> None:
                out = (f"event: {event}\n" if event else "") + f"data: {data if isinstance(data, str) else json.dumps(data)}\n\n"
                self.wfile.write(out.encode())
                self.wfile.flush()

            def _pieces(self, mode: str) -> List[str]:
                if mode in ("slow", "hang"):
                    return [f"part{i} " for i in range(200)]
                if mode == "empty":
                    return []
                words = provider.reply.split(" ")
                return [w + (" " if i < len(words) - 1 else "") for i, w in enumerate(words)]

            def _stream_openai(self, body: Dict[str, Any], mode: str) -> None:
                if mode == "hang":
                    self._ev({"id": "chatcmpl-mock", "choices": [{"index": 0, "delta": {"role": "assistant"}}]})
                    time.sleep(30)
                    return
                if mode in ("alive", "thinks"):  # signs of life without content, or thinking that takes its time
                    for _ in range(300 if mode == "alive" else 12):
                        self._ev({"id": "chatcmpl-mock", "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""} if mode == "alive"
                                                                      else {"reasoning_content": "hm "}}]})
                        time.sleep(0.1)
                if mode == "reasoning":
                    self._ev({"id": "chatcmpl-mock", "choices": [{"index": 0, "delta": {"reasoning_content": "thinking..."}}]})
                for p in self._pieces(mode):
                    self._ev({"id": "chatcmpl-mock", "choices": [{"index": 0, "delta": {"content": p}}]})
                    if mode == "slow":
                        time.sleep(0.05)
                if mode == "truncated":
                    return
                self._ev({"id": "chatcmpl-mock", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
                if (body.get("stream_options") or {}).get("include_usage"):
                    usage: Dict[str, Any] = {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150}
                    if mode == "cost":
                        usage["cost"] = 0.00042
                    if mode == "zero_usage":
                        usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
                    self._ev({"id": "chatcmpl-mock", "choices": [], "usage": usage})
                self._ev("[DONE]")

            def _stream_anthropic(self, body: Dict[str, Any], mode: str) -> None:
                self._ev({"type": "message_start", "message": {"id": "msg_mock", "type": "message", "role": "assistant",
                                                               "content": [], "usage": {"input_tokens": 77, "output_tokens": 1}}},
                         "message_start")
                self._ev({"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
                         "content_block_start")
                self._ev({"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "hmm"}},
                         "content_block_delta")
                self._ev({"type": "ping"}, "ping")
                for p in self._pieces(mode):
                    self._ev({"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": p}},
                             "content_block_delta")
                    if mode == "slow":
                        time.sleep(0.05)
                if mode == "truncated":
                    return
                self._ev({"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 25}},
                         "message_delta")
                self._ev({"type": "message_stop"}, "message_stop")

            def _complete(self, body: Dict[str, Any], anthropic: bool) -> None:
                if anthropic:
                    return self._send_json(200, {"id": "msg_mock", "type": "message", "role": "assistant",
                                                 "content": [{"type": "text", "text": provider.reply}],
                                                 "stop_reason": "end_turn", "usage": {"input_tokens": 10, "output_tokens": 5}})
                self._send_json(200, {"id": "chatcmpl-mock", "object": "chat.completion",
                                      "choices": [{"index": 0, "message": {"role": "assistant", "content": provider.reply},
                                                   "finish_reason": "stop"}],
                                      "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self) -> "MockProvider":
        self.thread.start()
        return self

    def __exit__(self, *a: Any) -> None:
        self.server.shutdown()
        self.server.server_close()

    def posts(self) -> List[Dict[str, Any]]:
        return [r for r in self.requests if r["method"] == "POST"]


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


# ---------------------------------------------------------------------------------------------------- adapters


class AdapterProtocolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.srv = MockProvider(require_key=KEY).__enter__()
        self.addCleanup(self.srv.__exit__)
        self.oa = OpenAIChatAdapter()
        self.an = AnthropicMessagesAdapter()

    def _oa_call(self, **kw: Any):
        args = dict(base_url=self.srv.origin + "/v1", api_key=KEY, bound_origin=self.srv.origin, model_id="mock-small",
                    system_prompt="sys", user_prompt="hi", max_tokens=64)
        args.update(kw)
        return self.oa.call(**args)

    def test_openai_compatible_streaming_delivers_text_as_it_arrives_with_reported_usage(self) -> None:
        deltas: List[str] = []
        res = self._oa_call(on_text_delta=deltas.append, options={"stream_usage": True})
        self.assertEqual(res.outcome, "completed")
        self.assertEqual(res.text, "Hello from the mock provider.")
        self.assertGreater(len(deltas), 3)
        self.assertEqual("".join(deltas), res.text)
        self.assertEqual(res.usage, {"input_tokens": 120, "output_tokens": 30, "total_tokens": 150})
        self.assertIsNone(res.reported_cost)
        self.assertEqual(res.finish_reason, "stop")
        req = self.srv.posts()[0]
        self.assertEqual(req["path"], "/v1/chat/completions")
        self.assertEqual(req["headers"]["authorization"], f"Bearer {KEY}")
        self.assertEqual(req["body"]["messages"], [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}])
        self.assertEqual(req["body"]["max_tokens"], 64)
        self.assertTrue(req["body"]["stream"])
        self.assertEqual(req["body"]["stream_options"], {"include_usage": True})
        self.assertNotIn("temperature", req["body"])  # sent only when the user sets one

    def test_options_follow_the_provider_and_reasoning_text_stays_out_of_the_reply(self) -> None:
        self.srv.mode = "reasoning"
        res = self._oa_call(options={"stream_usage": False, "max_tokens_field": "max_completion_tokens"}, temperature=0.3)
        body = self.srv.posts()[0]["body"]
        self.assertNotIn("stream_options", body)
        self.assertNotIn("max_tokens", body)
        self.assertEqual(body["max_completion_tokens"], 64)
        self.assertEqual(body["temperature"], 0.3)
        self.assertEqual(res.text, "Hello from the mock provider.")
        self.assertIsNone(res.usage)  # not asked for, not reported: not invented

    def test_a_reported_cost_is_copied_exactly(self) -> None:
        self.srv.mode = "cost"
        res = self._oa_call(options={"stream_usage": True})
        self.assertEqual(res.reported_cost, "0.00042")

    def test_non_streaming_mode(self) -> None:
        res = self._oa_call(streaming=False)
        self.assertEqual((res.outcome, res.text, res.usage["output_tokens"]), ("completed", "Hello from the mock provider.", 5))
        self.assertFalse(self.srv.posts()[0]["body"]["stream"])

    def test_a_provider_without_keys_receives_no_authentication_header(self) -> None:
        with MockProvider() as local:
            res = self.oa.call(base_url=local.origin + "/v1", api_key=None, bound_origin=None, model_id="m",
                               system_prompt="s", user_prompt="u", max_tokens=8)
            self.assertEqual(res.outcome, "completed")
            hdrs = local.posts()[0]["headers"]
            self.assertNotIn("authorization", hdrs)
            self.assertNotIn("x-api-key", hdrs)

    def test_anthropic_messages_native_protocol(self) -> None:
        deltas: List[str] = []
        res = self.an.call(base_url=self.srv.origin, api_key=KEY, bound_origin=self.srv.origin, model_id="claude-mock-1",
                           system_prompt="sys", user_prompt="hi", max_tokens=99, on_text_delta=deltas.append)
        self.assertEqual(res.outcome, "completed")
        self.assertEqual(res.text, "Hello from the mock provider.")  # the thinking block is not part of the reply
        self.assertEqual("".join(deltas), res.text)
        self.assertEqual(res.usage, {"input_tokens": 77, "output_tokens": 25})
        self.assertEqual(res.request_id, "req_mock_stream")
        self.assertEqual(res.finish_reason, "end_turn")
        req = self.srv.posts()[0]
        self.assertEqual(req["path"], "/v1/messages")
        self.assertEqual(req["headers"]["x-api-key"], KEY)
        self.assertEqual(req["headers"]["anthropic-version"], "2023-06-01")
        self.assertNotIn("authorization", req["headers"])
        self.assertEqual(req["body"]["system"], "sys")
        self.assertEqual(req["body"]["messages"], [{"role": "user", "content": "hi"}])
        self.assertEqual(req["body"]["max_tokens"], 99)
        res2 = self.an.call(base_url=self.srv.origin, api_key=KEY, bound_origin=self.srv.origin, model_id="claude-mock-1",
                            system_prompt="sys", user_prompt="hi", max_tokens=9, streaming=False)
        self.assertEqual((res2.outcome, res2.text, res2.usage), ("completed", "Hello from the mock provider.",
                                                                 {"input_tokens": 10, "output_tokens": 5}))

    def test_redirects_are_never_followed_so_the_key_goes_nowhere_else(self) -> None:
        with MockProvider() as elsewhere:
            self.srv.mode = "redirect"
            self.srv.redirect_to = elsewhere.origin
            res = self._oa_call()
            self.assertEqual((res.outcome, res.http_status), ("redirect_refused", 307))
            disc = self.oa.discover(base_url=self.srv.origin + "/v1", api_key=KEY, bound_origin=self.srv.origin)
            self.assertFalse(disc.ok)
            self.assertEqual(elsewhere.requests, [])

    def test_a_key_is_only_sent_to_the_address_it_was_saved_for(self) -> None:
        with self.assertRaises(AdapterRefused):
            self._oa_call(bound_origin="https://api.example.com")
        with self.assertRaises(AdapterRefused):
            self._oa_call(bound_origin=None)
        self.assertFalse(self.oa.discover(base_url=self.srv.origin + "/v1", api_key=KEY, bound_origin="https://x.example").ok)
        self.assertEqual(self.srv.requests, [])

    def test_cancellation_closes_the_stream_at_once(self) -> None:
        self.srv.mode = "slow"
        cancel = threading.Event()
        hooks: List[Callable[[], None]] = []
        got: List[str] = []

        def on_delta(piece: str) -> None:
            got.append(piece)
            if len(got) == 3:
                cancel.set()
                for h in hooks:
                    h()

        t0 = time.monotonic()
        res = self._oa_call(on_text_delta=on_delta, cancel_event=cancel, register_cancel_hook=hooks.append)
        self.assertEqual(res.outcome, "cancelled")
        self.assertTrue(res.upstream_close_attempted)
        self.assertLess(time.monotonic() - t0, 5.0)  # 200 parts at 50 ms each would take 10 s
        self.assertTrue(res.text.startswith("part0 part1 part2"))
        self.assertTrue(res.connection_established)
        self.assertTrue(self.srv.client_gone.wait(5.0))  # the provider saw the connection close

    def test_cancelled_before_sending_sends_nothing(self) -> None:
        cancel = threading.Event()
        cancel.set()
        res = self._oa_call(cancel_event=cancel)
        self.assertEqual((res.outcome, res.connection_established), ("cancelled", False))
        self.assertEqual(self.srv.requests, [])

    def test_failures_are_classified_without_leaking_the_key(self) -> None:
        self.srv.mode = "truncated"
        self.assertEqual(self._oa_call().outcome, "protocol_error")
        self.srv.mode = "http500"
        res = self._oa_call()
        self.assertEqual((res.outcome, res.http_status), ("http_error", 500))
        self.srv.mode = "ok"
        res = self._oa_call(api_key=OTHER_KEY)  # wrong key: the server echoes the Authorization header back
        self.assertEqual((res.outcome, res.http_status), ("http_error", 401))
        self.assertNotIn(OTHER_KEY, res.error or "")
        self.assertIn("<REDACTED>", res.error or "")
        closed = self.oa.call(base_url=f"http://127.0.0.1:{_free_port()}/v1", api_key=None, bound_origin=None,
                              model_id="m", system_prompt="s", user_prompt="u", max_tokens=8)
        self.assertEqual((closed.outcome, closed.connection_established), ("network_error", False))

    def test_time_limits_apply(self) -> None:
        self.srv.mode = "hang"
        t0 = time.monotonic()
        res = self._oa_call(timeouts={"overall_deadline": 1.0})
        self.assertEqual(res.outcome, "timeout")
        self.assertLess(time.monotonic() - t0, 6.0)
        res = self._oa_call(timeouts={"initial_response": 0.5, "stream_inactivity": 0.5})
        self.assertEqual(res.outcome, "timeout")

    def test_a_reply_that_only_shows_signs_of_life_is_ended_and_thinking_is_not(self) -> None:
        """28 Dec 2026: 153 empty events in 611 seconds, then the provider broke off."""
        self.srv.mode, t0 = "alive", time.monotonic()
        res = self._oa_call(timeouts={"no_progress": 0.8})
        self.assertEqual((res.outcome, res.stuck, res.text, res.first_part_seconds), ("timeout", True, "", None))
        self.assertIn("no part of an answer came", res.error)
        self.assertLess(time.monotonic() - t0, 4.0)
        self.srv.mode = "thinks"  # 1.2 seconds of thinking, always something new
        res = self._oa_call(timeouts={"no_progress": 0.8})
        self.assertEqual((res.outcome, res.stuck, res.text), ("completed", False, self.srv.reply))
        self.assertLess(res.first_part_seconds, 0.8)
        self.srv.mode = "hang"  # nothing at all after the first sign
        self.assertTrue(self._oa_call(timeouts={"no_progress": 0.8}).stuck)

    def test_model_discovery_is_a_free_list_request(self) -> None:
        res = self.oa.discover(base_url=self.srv.origin + "/v1", api_key=KEY, bound_origin=self.srv.origin)
        self.assertTrue(res.ok)
        self.assertEqual([m.model_id for m in res.models], ["mock-small", "mock-large"])
        self.assertIsNone(res.models[0].pricing)  # no price listed: none invented
        self.assertEqual(res.models[1].pricing, {"input_per_mtok": "0.5", "output_per_mtok": "1.5", "source": "provider_listed"})
        self.assertEqual(res.models[1].context_length, 32768)
        an = self.an.discover(base_url=self.srv.origin, api_key=KEY, bound_origin=self.srv.origin)
        self.assertEqual([(m.model_id, m.display_name) for m in an.models], [("claude-mock-1", "Claude Mock 1")])
        self.assertEqual(self.srv.posts(), [])  # never a model call
        self.assertEqual(self.srv.requests[-1]["headers"]["x-api-key"], KEY)

    def test_the_model_list_is_fetched_compressed_and_bounded(self) -> None:
        import gzip
        import http.server

        from integration import provider_adapters

        listed = {"data": [{"id": "music", "architecture": {"output_modalities": ["text", "audio"]}},
                           {"id": "text-1", "architecture": {"output_modalities": ["text"]}}, {"id": "plain"}]}
        asked: List[str] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                asked.append(self.headers.get("Accept-Encoding", ""))
                body = gzip.compress(json.dumps(listed).encode())
                self.send_response(200)
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_a: Any) -> None:
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = f"http://127.0.0.1:{srv.server_address[1]}/v1"
        res = self.oa.discover(base_url=base, api_key=None, bound_origin=None)
        self.assertIn("gzip", asked[0])
        self.assertTrue(res.ok, res.error)
        self.assertEqual([m.model_id for m in res.models], ["text-1", "plain", "music"])  # nothing hidden, text first
        with mock.patch.object(provider_adapters, "MAX_MODEL_LIST_BYTES", 50):  # counted after decompression
            big = self.oa.discover(base_url=base, api_key=None, bound_origin=None)
        self.assertFalse(big.ok)
        self.assertIn("larger than expected", str(big.error))

    def test_server_sent_event_parsing_follows_the_standard_and_is_lenient_at_the_end(self) -> None:
        chunks = [b": comment\n", b"event: a\r\ndata: 1\n", b"data: 2\n\n", b"data:3\n", b"\n", b"data: tail"]
        self.assertEqual(list(iter_sse_events(iter(chunks))), [("a", "1\n2"), ("message", "3"), ("message", "tail")])


# ---------------------------------------------------------------------------------------------------- configuration


def _doc(providers: List[Dict[str, Any]], roles: Dict[str, Any]) -> Dict[str, Any]:
    return {"schema": rc.SCHEMA, "origin": "user_configuration", "providers": providers, "roles": roles}


def _prov(pid: str, base_url: str, *, adapter: str = "openai_chat", key: bool = True, billing: str = "provider",
          **extra: Any) -> Dict[str, Any]:
    cred = ({"source": "keyring", "required": True, "bound_origin": rc.endpoint_origin(base_url)} if key
            else {"source": "none", "required": False})
    return {"id": pid, "label": pid.title(), "adapter": adapter, "base_url": base_url, "credential": cred,
            "billing": billing, **extra}


class ConfigurationTests(unittest.TestCase):
    def test_any_compatible_address_and_model_can_be_configured_and_presets_are_valid(self) -> None:
        doc = _doc([_prov("myhost", "https://llm.my-company.example/openai/v1"),
                    _prov("local", "http://127.0.0.1:9999/v1", key=False, billing="none")],
                   {"luna": {"provider": "local", "primary": {"model_id": "qwen3:8b"}},
                    "sol": {"provider": "myhost", "primary": {"model_id": "org/any-model-name:v2"}}})
        v = rc.validate_document(doc)
        self.assertEqual(v["roles"]["sol"]["primary"].endpoint, "/chat/completions")
        self.assertEqual(v["roles"]["luna"]["model_extras"]["qwen3:8b"]["cost_class"], "free")
        self.assertEqual(v["roles"]["sol"]["model_extras"]["org/any-model-name:v2"]["cost_class"], "unknown")
        for p in rc.PRESETS:
            if p["base_url"]:
                rc._validate_profile({"id": "x" + p["preset"][:20], "label": p["label"], "adapter": p["adapter"],
                                      "base_url": p["base_url"], "billing": p["billing"], "options": p["options"],
                                      "credential": {"source": "keyring" if p["credential_required"] else "none"}})
        self.assertEqual({p["adapter"] for p in rc.PRESETS}, {"openai_chat", "anthropic_messages"})

    def test_a_free_model_never_falls_back_to_one_that_may_charge(self) -> None:
        provs = [_prov("local", "http://127.0.0.1:9999/v1", key=False, billing="none"),
                 _prov("paid", "https://api.paid.example/v1")]
        bad = _doc(provs, {"sol": {"provider": "local", "primary": {"model_id": "llama"},
                                   "fallback": {"provider": "paid", "model_id": "big"}}})
        with self.assertRaises(rc.RuntimeConfigError) as ctx:
            rc.validate_document(bad)
        self.assertIn("FREE_TO_PAID_FALLBACK_REFUSED", str(ctx.exception))
        free_tier = _doc(provs, {"sol": {"provider": "paid", "primary": {"model_id": "free-model", "cost_class": "free"},
                                         "fallback": {"model_id": "unknown-price"}}})
        with self.assertRaises(rc.RuntimeConfigError):
            rc.validate_document(free_tier)
        ok = _doc(provs, {"sol": {"provider": "paid", "primary": {"model_id": "a", "cost_class": "free"},
                                  "fallback": {"model_id": "b", "pricing": {"input_per_mtok": "0", "output_per_mtok": "0"}}}})
        rc.validate_document(ok)  # free to free is fine
        paid_first = _doc(provs, {"sol": {"provider": "paid", "primary": {"model_id": "a"},
                                          "fallback": {"provider": "local", "model_id": "llama"}}})
        rc.validate_document(paid_first)

    def test_editing_providers_keeps_keys_tied_to_their_address(self) -> None:
        doc = _doc([], {})
        doc, pid = rc.upsert_provider(doc, provider_id=None, label="My Service", adapter="openai_chat",
                                      base_url="https://a.example/v1", credential_source="keyring", key_saved_for_address=True)
        self.assertEqual(pid, "my-service")
        self.assertEqual(doc["providers"][0]["credential"]["bound_origin"], "https://a.example")
        moved, _ = rc.upsert_provider(doc, provider_id=pid, label="My Service", adapter="openai_chat",
                                      base_url="https://b.example/v1", credential_source="keyring")
        self.assertEqual(moved["providers"][0]["credential"]["bound_origin"], "https://a.example")  # not the new address
        prof = rc._validate_profile(moved["providers"][0])
        self.assertEqual(rc.resolve_profile_credential(prof, state_root="/nonexistent")[1], "endpoint_changed")
        env, _ = rc.upsert_provider(moved, provider_id=pid, label="My Service", adapter="openai_chat",
                                    base_url="https://b.example/v1", credential_source="environment", env_var="MY_KEY")
        self.assertIsNone(env["providers"][0]["credential"]["bound_origin"])  # an env key must be confirmed for it
        env, _ = rc.upsert_provider(env, provider_id=pid, label="My Service", adapter="openai_chat",
                                    base_url="https://b.example/v1", credential_source="environment", env_var="MY_KEY",
                                    confirm_env_key_for_address=True)
        self.assertEqual(env["providers"][0]["credential"]["bound_origin"], "https://b.example")
        with self.assertRaises(rc.RuntimeConfigError):
            rc.upsert_provider(doc, provider_id=None, label="x", adapter="openai_chat", base_url="http://remote.example/v1",
                               credential_source="none")  # plain http leaves this computer: refused
        assigned = rc.assign_role(doc, "sol", provider_id=pid, model={"model_id": "m1"})
        with self.assertRaises(rc.RuntimeConfigError) as ctx:
            rc.remove_provider(assigned, pid)
        self.assertIn("PROVIDER_IN_USE", str(ctx.exception))
        self.assertEqual(rc.remove_provider(doc, pid)["providers"], [])


class FloodgatePreflightDestinationTests(unittest.TestCase):
    def test_the_floodgate_key_is_never_sent_to_another_providers_address(self) -> None:
        self.assertIsNone(check_preflight_destinations(base_url="https://api.floodgate.dev/v1",
                                                       catalog_url="https://floodgate.dev/api/payg/catalog",
                                                       usage_url="https://floodgate.dev/api/usage/token/"))
        self.assertIsNone(check_preflight_destinations(base_url="http://127.0.0.1:5000/v1",
                                                       catalog_url="http://127.0.0.1:5000/api/payg/catalog",
                                                       usage_url="http://127.0.0.1:5000/api/usage/token/"))
        with mock.patch("integration.live_floodgate_transport.requests.get") as get:
            with self.assertRaises(FloodgateTransportError) as ctx:
                fetch_and_verify_live_floodgate_preflight(
                    api_key=KEY, frozen_config=None, operator_boundary=None,  # type: ignore[arg-type]
                    base_url="http://127.0.0.1:5000/v1")  # default catalog and usage addresses are floodgate.dev
            self.assertIn("PREFLIGHT_DESTINATION_MISMATCH", str(ctx.exception))
            self.assertEqual(get.call_count, 0)


# ---------------------------------------------------------------------------------------------------- transport


class _TransportBase(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory(prefix="provider_engine_")
        self.addCleanup(self._td.cleanup)
        self.root = Path(self._td.name)
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.boundary = TrustedLocalOperatorBoundary(key_path=self.state / "operator.key")
        self.boundary.ensure_key_initialized()
        self.paid = MockProvider(require_key=KEY).__enter__()
        self.addCleanup(self.paid.__exit__)
        self.local = MockProvider().__enter__()
        self.addCleanup(self.local.__exit__)
        self.keyring = MemoryKeyringBackend()
        self.keyring.store_provider_credential(state_root=self.state, provider="p-paid", endpoint_origin=self.paid.origin,
                                               secret_value=KEY)

    def configure(self, *, sol_extra: Optional[Dict[str, Any]] = None, paid_extra: Optional[Dict[str, Any]] = None,
                  sol_provider: str = "paid", sol_model: str = "mock-large",
                  luna_provider: str = "local", luna_model: str = "llama-local",
                  sol_fallback: Optional[Dict[str, Any]] = None) -> rc.OperationalConfig:
        doc = _doc([_prov("paid", self.paid.origin + "/v1", options={"stream_usage": True}, **(paid_extra or {})),
                    _prov("anth", self.paid.origin, adapter="anthropic_messages"),
                    _prov("local", self.local.origin + "/v1", key=False, billing="none")],
                   {"luna": {"provider": luna_provider, "primary": {"model_id": luna_model}},
                    "sol": {"provider": sol_provider, "primary": {"model_id": sol_model, **(sol_extra or {})},
                             **({"fallback": sol_fallback} if sol_fallback else {})}})
        doc["providers"][1]["credential"]["keyring_id"] = "p-paid"  # the same key, saved for the same address
        rc.write_operational_config(self.state, doc, boundary=self.boundary)
        with NO_ARCHIVE:
            return rc.load_operational_config(self.state, boundary=self.boundary)

    def project(self, op: rc.OperationalConfig, pid: str = "p1") -> ProjectStateStore:
        ws = self.root / f"ws_{pid}"
        ws.mkdir()
        store = ProjectStateStore(self.state / "projects" / pid / "orchestrator.db", enable_orchestrator_v2_schema=True)
        store.create_or_load_project(project_id=pid, objective="", constraints=[], workspace_path=str(ws),
                                     active_luna_model=op.system.luna.primary.model_id,
                                     active_sol_model=op.system.sol.primary.model_id)
        ensure_owner_standing_project_policy(store=store, boundary=self.boundary, frozen_config=op.system, project_id=pid,
                                             workspace_dir=ws, owner_actor="local_owner", now_epoch=time.time())
        res = sync_grants_from_active_project_policy(store=store, boundary=self.boundary, frozen_config=op.system,
                                                     project_id=pid, workspace_dir=ws, now_epoch=time.time())
        self.assertTrue(res.get("synced"), res)
        self.ws = ws
        return store

    def transport(self, op: rc.OperationalConfig, store: ProjectStateStore, pid: str = "p1") -> ProviderWorkflowTransport:
        return ProviderWorkflowTransport(project_id=pid, workspace_dir=self.ws, frozen_config=op.system, operational=op,
                                         project_store=store, operator_boundary=self.boundary,
                                         credential_state_root=self.state, keyring=self.keyring)

    @staticmethod
    def conv(n: int = 1) -> Dict[str, Any]:
        return {"owner_message_id": f"m{n}", "assistant_message_id": f"a{n}", "owner_message": "Hello?",
                "conversation_history": []}

    def invoke(self, t: Any, op: rc.OperationalConfig, role: str = "sol", n: int = 1, **kw: Any):
        return t.invoke(role=role, model=op.system.get_role(role).primary, turn_type=kw.pop("turn_type", "conversation"),
                        task_id=None, attempt_index=kw.pop("attempt_index", 0), prompt_payload=kw.pop("payload", self.conv(n)),
                        **kw)


class ProviderTransportTests(_TransportBase):
    def test_a_project_can_be_planned_again_but_one_planning_step_is_sent_once(self) -> None:
        op = self.configure()
        store = self.project(op)
        plan = {"turn_type": "plan", "attempt_index": 1, "payload": {"objective": "x"}}
        first = self.invoke(self.transport(op, store), op, **plan)
        self.assertTrue(first.completed, first.error_message)
        with self.assertRaisesRegex(Exception, "DUPLICATE_PAID_DISPATCH_BLOCKED"):
            self.invoke(self.transport(op, store), op, **dict(plan, payload={"objective": "x"}))
        store.record_artifact(project_id="p1", task_id=None, role="sol", model_id=first.model_id, turn_type="plan",
                              response_origin=first.response_origin, source_reference="s", decision_summary="d", payload_text="answer")
        self.assertTrue(self.invoke(self.transport(op, store), op, **dict(plan, payload={"objective": "y"})).completed)

    def test_a_conversation_reply_streams_from_the_configured_provider(self) -> None:
        op = self.configure()
        store = self.project(op)
        deltas: List[str] = []
        resp = self.invoke(self.transport(op, store), op, on_text_delta=deltas.append)
        self.assertTrue(resp.completed, resp.error_message)
        self.assertEqual(resp.response_text, "Hello from the mock provider.")
        self.assertEqual("".join(deltas), resp.response_text)
        self.assertEqual(resp.response_origin, "LIVE_MODEL_GENERATED")
        self.assertTrue(resp.live_grant_id)
        self.assertTrue(resp.external_outcome_already_recorded)
        out = store.list_external_outcomes("p1")[0]
        self.assertEqual(out["outcome_status"], "COMMITTED")
        self.assertIsNone(out["actual_billed_micro_usd"])  # the provider reported no cost: none invented
        self.assertEqual(out["details"]["cost"]["status"], "unknown")
        self.assertEqual(out["details"]["cost"]["usage"], {"input_tokens": 120, "output_tokens": 30, "total_tokens": 150})
        self.assertTrue(out["details"]["dispatched_to_network"])
        tel = store.list_dispatch_telemetry("p1")
        self.assertEqual(len(tel), 1)
        self.assertEqual(len(self.paid.posts()), 1)
        self.assertEqual(self.paid.posts()[0]["headers"]["authorization"], f"Bearer {KEY}")

    def test_a_plan_in_ordinary_words_is_an_answer_but_a_review_is_not(self) -> None:
        """The provider worked: the planner explains the format and asks again, so the model is not marked unavailable."""
        op = self.configure()
        store = self.project(op)
        t = self.transport(op, store)
        plan = self.invoke(t, op, turn_type="plan", payload={"objective": "x"})
        self.assertTrue(plan.completed, plan.error_message)
        ok, why = validate_live_model_output(role="sol", turn_type="sol_review", response_text=plan.response_text, review_mode=True)
        self.assertFalse(ok)
        self.assertIn("INVALID_JSON_OUTPUT", why)
        # The engine approves nothing without a readable review, so a wrong form is no reason to call the model unavailable.
        self.assertTrue(check_live_answer(role="sol", turn_type="sol_review", response_text="Fine.", review_mode=True)[0])
        self.assertFalse(check_live_answer(role="sol", turn_type="sol_review", response_text="", review_mode=True)[0])
        self.assertFalse(check_live_answer(role="luna", turn_type="state_update", response_text="Fine.")[0])
        grabs = json.dumps({"evaluated_task_id": "T1", "auto_approve_human_gates": True})
        self.assertIn("MODEL_SELF_AUTHORIZATION_BLOCKED", check_live_answer(role="sol", turn_type="post_execution_eval", response_text=grabs)[1])
        self.assertFalse(check_live_answer(role="sol", turn_type="post_execution_eval", response_text=grabs)[0])

    def test_the_key_never_reaches_storage_or_telemetry(self) -> None:
        op = self.configure()
        store = self.project(op)
        self.invoke(self.transport(op, store), op)
        self.paid.require_key = OTHER_KEY  # the provider now refuses and echoes the key it got
        r = self.invoke(self.transport(op, store), op, n=2)
        self.assertFalse(r.completed)
        self.assertEqual(r.transport_diagnostics["error_category"], "PROVIDER_AUTH_REJECTED")
        for f in (self.state / "projects" / "p1").iterdir():
            self.assertNotIn(KEY.encode(), f.read_bytes(), f.name)
        self.assertNotIn(KEY.encode(), rc.config_path(self.state).read_bytes())

    def test_each_role_uses_its_own_provider_and_local_models_need_no_key(self) -> None:
        op = self.configure()
        store = self.project(op)
        routed = RoleRoutedTransport(operational=op, provider_factory=lambda prof: self.transport(op, store))
        luna = self.invoke(routed, op, role="luna", n=1)
        sol = self.invoke(routed, op, role="sol", n=2)
        self.assertTrue(luna.completed and sol.completed)
        self.assertEqual(len(self.local.posts()), 1)
        self.assertEqual(self.local.posts()[0]["body"]["model"], "llama-local")
        self.assertNotIn("authorization", self.local.posts()[0]["headers"])
        self.assertEqual(self.paid.posts()[0]["body"]["model"], "mock-large")
        luna_out = [o for o in store.list_external_outcomes("p1") if o["role"] == "luna"][0]
        self.assertEqual((luna_out["details"]["cost"]["status"], luna_out["actual_billed_micro_usd"]), ("none_declared", 0))

    def test_anthropic_route_through_the_transport(self) -> None:
        op = self.configure(sol_provider="anth", sol_model="claude-mock-1")
        store = self.project(op)
        resp = self.invoke(self.transport(op, store), op)
        self.assertTrue(resp.completed, resp.error_message)
        self.assertEqual(self.paid.posts()[0]["path"], "/v1/messages")
        self.assertEqual(self.paid.posts()[0]["headers"]["x-api-key"], KEY)

    def test_the_same_request_is_never_sent_twice(self) -> None:
        op = self.configure()
        store = self.project(op)
        t = self.transport(op, store)
        self.assertTrue(self.invoke(t, op).completed)
        with self.assertRaises(ProviderTransportError) as ctx:
            self.invoke(t, op)  # the same message, the same attempt
        self.assertIn("DUPLICATE_PAID_DISPATCH_BLOCKED", str(ctx.exception))
        self.assertEqual(len(self.paid.posts()), 1)
        self.assertTrue(self.invoke(t, op, attempt_index=1).completed)  # a new attempt is a new request

    def test_cost_is_reported_estimated_or_unknown_never_invented(self) -> None:
        op = self.configure(paid_extra={"reported_cost_currency": "USD"})
        store = self.project(op)
        self.paid.mode = "cost"
        self.invoke(self.transport(op, store), op)
        out = store.list_external_outcomes("p1")[0]
        self.assertEqual((out["details"]["cost"]["status"], out["details"]["cost"]["amount"]), ("reported", "0.00042"))
        self.assertEqual(out["actual_billed_micro_usd"], 420)

        op = self.configure(sol_extra={"pricing": {"input_per_mtok": "2", "output_per_mtok": "10", "source": "user_entered"}})
        store = self.project(op, pid="p2")
        self.paid.mode = "ok"
        self.invoke(self.transport(op, store, pid="p2"), op)
        out = store.list_external_outcomes("p2")[0]
        self.assertEqual(out["details"]["cost"]["status"], "estimated")
        self.assertEqual(out["details"]["cost"]["amount"], "0.00054")  # 120 × 2/1M + 30 × 10/1M
        self.assertIsNone(out["actual_billed_micro_usd"])  # an estimate is never recorded as a bill

    def test_a_reply_the_provider_broke_off_is_listed_but_does_not_stop_the_work(self) -> None:
        op = self.configure()
        store = self.project(op)
        t = self.transport(op, store)
        self.paid.mode = "truncated"
        r = self.invoke(t, op, turn_type="plan", payload={"objective": "x"})
        self.assertFalse(r.completed)
        self.assertEqual(store.list_external_outcomes("p1")[0]["outcome_status"], "UNRESOLVED_LIABILITY")
        self.assertEqual(store.list_blocking_liabilities("p1"), [])
        self.paid.mode = "ok"
        self.assertTrue(self.invoke(t, op, turn_type="plan", payload={"objective": "x"}).completed)  # the very same request again
        self.assertEqual(len(self.paid.posts()), 2)
        self.assertEqual([o["outcome_status"] for o in store.list_external_outcomes("p1")], ["UNRESOLVED_LIABILITY", "COMMITTED"])

    def test_a_request_whose_end_nobody_saw_still_stops_the_work(self) -> None:
        op = self.configure()
        store = self.project(op)
        t = self.transport(op, store)
        store.record_external_outcome(project_id="p1", task_id=None, role="sol", model_id="mock-large", attempt_id="x",
                                      outcome_status="UNRESOLVED_LIABILITY", details={"dispatched_to_network": True})
        with self.assertRaises(LiabilityBlockedTransportError):
            self.invoke(t, op, turn_type="plan", payload={"objective": "y"})
        self.assertEqual(self.paid.posts(), [])
        self.assertTrue(self.invoke(t, op, n=9).completed)  # the owner's own new chat message is still answered

    def test_refusals_and_interruptions_on_free_providers_cost_nothing(self) -> None:
        op = self.configure()
        store = self.project(op)
        t = self.transport(op, store)
        self.paid.mode = "http400"
        self.invoke(t, op, n=1)
        self.local.mode = "truncated"
        self.invoke(t, op, role="luna", n=2)
        statuses = [o["outcome_status"] for o in store.list_external_outcomes("p1")]
        self.assertEqual(statuses, ["RECONCILED_ZERO_COST", "RECONCILED_ZERO_COST"])
        self.assertEqual(store.list_blocking_liabilities("p1"), [])

    def test_a_provider_that_says_it_is_busy_did_not_charge(self) -> None:
        def settled(status: int, body: Any, usage: Any = None) -> str:
            r = ProviderCallResult(outcome="http_error", http_status=status, connection_established=True, usage=usage,
                                   error=body if isinstance(body, str) else json.dumps(body))
            return ProviderWorkflowTransport._settle({"billing": "unknown"}, r, {})[0]

        queue = {"error": {"message": "The service is busy and the admission queue is full. Please retry shortly.",
                           "type": "rate_limit_error", "code": "LX-503-QUEUE"}}
        limit = {"error": {"message": "Too many requests", "type": "requests", "code": "rate_limit_exceeded"}}
        for status, body in ((503, queue), (429, queue), (429, limit)):
            self.assertEqual(settled(status, body), "RECONCILED_ZERO_COST", body)
        unknown = [(500, queue, None), (502, queue, None), (503, "", None), (503, "queue is full", None), (503, "[]", None),
                   (503, {"error": "busy"}, None), (503, {"error": {"type": "server_error"}}, None),
                   (503, queue, {"input_tokens": 9, "output_tokens": 0})]
        for status, body, usage in unknown:  # anything less clear still stops the work and asks the owner
            self.assertEqual(settled(status, body, usage), "UNRESOLVED_LIABILITY", (status, body))

    def test_owner_cancellation_mid_reply(self) -> None:
        op = self.configure()
        store = self.project(op)
        self.local.mode = "slow"
        cancel = threading.Event()
        hooks: List[Callable[[], None]] = []
        n = {"c": 0}

        def on_delta(_p: str) -> None:
            n["c"] += 1
            if n["c"] == 2:
                cancel.set()
                for h in hooks:
                    h()

        r = self.invoke(self.transport(op, store), op, role="luna", on_text_delta=on_delta, cancel_event=cancel,
                        register_cancel_hook=hooks.append)
        self.assertFalse(r.completed)
        self.assertEqual(r.transport_diagnostics["error_category"], "CANCELLED_BY_OWNER")
        self.assertTrue(r.transport_diagnostics["upstream_close_attempted"])
        self.assertFalse(r.transport_diagnostics["upstream_confirmed_terminated"])

    def test_nothing_is_sent_without_a_key_grant_or_while_paused(self) -> None:
        op = self.configure()
        store = self.project(op)
        t = ProviderWorkflowTransport(project_id="p1", workspace_dir=self.ws, frozen_config=op.system, operational=op,
                                      project_store=store, operator_boundary=self.boundary,
                                      credential_state_root=self.state, keyring=MemoryKeyringBackend())
        with self.assertRaises(ProviderTransportError) as ctx:
            self.invoke(t, op)
        self.assertIn("PROVIDER_KEY_NOT_CONFIGURED", str(ctx.exception))

        def refuse() -> None:
            raise PermissionError("owner approval withdrawn")

        with self.assertRaises(PermissionError):
            self.invoke(self.transport(op, store), op, n=2, authorize_dispatch=refuse)
        self.assertEqual(store.list_external_outcomes("p1")[-1]["outcome_status"], "RECONCILED_ZERO_COST")
        store.set_operator_run_state("p1", "PAUSED")
        with self.assertRaises(ProviderTransportError) as ctx:  # automatic work waits while paused...
            self.invoke(self.transport(op, store), op, turn_type="plan", payload={"objective": "x"})
        self.assertIn("OPERATOR_RUN_STATE_PAUSED", str(ctx.exception))
        for g in store.list_live_project_authorizations("p1"):
            store.update_live_project_authorization_status(g["grant_id"], "REVOKED")
        with self.assertRaises(ProviderTransportError):  # ...and nothing at all is sent without a grant
            self.invoke(self.transport(op, store), op, n=3)
        self.assertEqual(self.paid.posts(), [])

    def test_a_changed_provider_address_needs_the_key_again(self) -> None:
        op = self.configure()
        doc = rc.current_document(self.state, op)
        with MockProvider() as moved:
            doc, _ = rc.upsert_provider(doc, provider_id="paid", label="Paid", adapter="openai_chat",
                                        base_url=moved.origin + "/v1", credential_source="keyring")
            rc.write_operational_config(self.state, doc, boundary=self.boundary)
            with NO_ARCHIVE:
                op2 = rc.load_operational_config(self.state, boundary=self.boundary)
            store = self.project(op2)
            with self.assertRaises(ProviderTransportError) as ctx:
                self.invoke(self.transport(op2, store), op2)
            self.assertIn("KEY_NOT_CONFIRMED_FOR_ADDRESS", str(ctx.exception))
            self.assertEqual(moved.requests, [])
            self.assertEqual(self.paid.requests, [])

    def test_old_grants_do_not_cover_a_new_provider(self) -> None:
        op = self.configure()
        store = self.project(op)
        op2 = self.configure(sol_provider="local", sol_model="mock-large")  # same model id and protocol, other provider
        with self.assertRaises(ProviderTransportError) as ctx:
            self.invoke(self.transport(op2, store), op2)
        self.assertIn("PROVIDER_BINDING_MISMATCH", str(ctx.exception))
        op3 = self.configure(sol_provider="anth", sol_model="mock-large")  # another protocol: its endpoint differs too
        with self.assertRaises(ProviderTransportError) as ctx:
            self.invoke(self.transport(op3, store), op3)
        self.assertIn("MISMATCH", str(ctx.exception))
        self.assertEqual(self.paid.posts() + self.local.posts(), [])
        before = store.get_active_project_execution_policy("p1")["approved_actions"]
        sync_grants_from_active_project_policy(store=store, boundary=self.boundary, frozen_config=op2.system,
                                               project_id="p1", workspace_dir=self.ws, now_epoch=time.time())
        self.assertEqual(store.get_active_project_execution_policy("p1")["approved_actions"], before)  # not broadened
        r = self.invoke(self.transport(op2, store), op2)
        self.assertTrue(r.completed, r.error_message)
        self.assertEqual(len(self.local.posts()), 1)


class ConversationThroughTheEngineTests(_TransportBase):
    """The product's own conversation path (LunaSolWorkflowEngine.run_conversation_turn) on a configured provider."""

    def engine(self, op: rc.OperationalConfig, store: ProjectStateStore) -> Any:
        from integration.workflow_engine import LunaSolWorkflowEngine

        routed = RoleRoutedTransport(operational=op, provider_factory=lambda prof: self.transport(op, store))
        return LunaSolWorkflowEngine(config=op.system, store=store, transport=routed, clock_fn=time.time, replay_only=False,
                                     allow_authorized_live_project_dispatch=True, operator_boundary=self.boundary,
                                     require_trusted_operator_proof=True)

    def test_three_broken_off_replies_lead_to_the_fallback_without_asking(self) -> None:
        """26 Dec 2026, the shirt blog: one reply was broken off, and all work stopped although a fallback model was set."""
        op = self.configure(sol_fallback={"provider": "local", "model_id": "llama-local"})
        store = self.project(op)
        self.paid.mode = "truncated"
        eng = self.engine(op, store)
        waits: List[float] = []
        eng.sleep_fn = waits.append
        resp, used_fallback, alert = eng._dispatch_role_r3(project_id="p1", role="sol", turn_type="plan", task_id=None, prompt_payload={"objective": "x"})
        self.assertEqual((resp.completed, resp.model_id, used_fallback, alert, waits), (True, "llama-local", True, None, [15.0, 30.0]))
        self.assertEqual((len(self.paid.posts()), len(self.local.posts())), (3, 1))
        self.assertEqual(unknown_costs(store, "p1"), 3)  # still on the list

    def test_a_model_that_is_stuck_twice_hands_the_request_to_the_next_one(self) -> None:
        op = self.configure(sol_fallback={"provider": "local", "model_id": "llama-local"})
        store = self.project(op)
        eng = self.engine(op, store)
        waits: List[float] = []
        eng.sleep_fn = waits.append
        self.paid.mode = "alive"
        ask = dict(project_id="p1", role="sol", turn_type="plan", task_id=None)
        with mock.patch("integration.provider_transport.stuck_after", lambda **_kw: 0.5):
            resp, used_fallback, alert = eng._dispatch_role_r3(**ask, prompt_payload={"objective": "x"})
            self.assertEqual((resp.completed, resp.model_id, used_fallback, alert, waits), (True, "llama-local", True, None, [15.0]))
            self.assertEqual((len(self.paid.posts()), len(self.local.posts()), unknown_costs(store, "p1")), (2, 1, 2))
            self.assertIsNone(store.get_model_route_state("p1", "sol", "mock-large")["active_incident_id"])  # still in use
            self.paid.mode = "ok"
            resp, used_fallback, _ = eng._dispatch_role_r3(**ask, prompt_payload={"objective": "y"})
        self.assertEqual((resp.model_id, used_fallback), ("mock-large", False))

    def test_a_model_whose_answer_nobody_can_use_is_left_out_for_that_request(self) -> None:
        op = self.configure(sol_fallback={"provider": "local", "model_id": "llama-local"})
        store = self.project(op)
        eng = self.engine(op, store)
        self.assertTrue(eng._another_model("p1", "sol", {"mock-large"}))
        self.assertFalse(eng._another_model("p1", "sol", {"mock-large", "llama-local"}))
        resp, used_fallback, _ = eng._dispatch_role_r3(project_id="p1", role="sol", turn_type="plan", task_id=None, prompt_payload={"objective": "x"},
                                                       not_models={"mock-large"})
        self.assertEqual((resp.model_id, used_fallback, self.paid.posts()), ("llama-local", True, []))

    def test_how_long_a_silent_model_is_waited_for(self) -> None:
        from integration.provider_transport import stuck_after

        op = self.configure(sol_fallback={"provider": "local", "model_id": "llama-local"})
        store = self.project(op)
        model = op.system.sol.primary
        far = {"base_url": "https://api.example.com/v1"}

        def limit(attempt: int, profile: Dict[str, Any] = far, config: Any = op.system, m: Any = model) -> float:
            return stuck_after(store=store, project_id="p1", config=config, profile=profile, role="sol", model=m, attempt_index=attempt)

        self.assertEqual([limit(n) for n in (0, 1, 2, 3)], [120.0, 120.0, 240.0, 240.0])
        for home in ("http://127.0.0.1:11434/v1", "http://192.168.1.20:8000/v1", "http://[::1]:1234/v1", "http://nas.local/v1", "http://localhost:1/v1"):
            self.assertEqual(limit(1, {"base_url": home}), 0.0, home)  # a model at home may be slow
        alone = self.configure().system
        self.assertEqual([limit(n, config=alone) for n in (1, 2, 3)], [120.0, 240.0, 0.0])  # no other model: the last try gets all the time
        store.record_external_outcome(project_id="p1", task_id=None, role="sol", model_id=model.model_id, attempt_id="slow", outcome_status="COMMITTED",
                                      details={"provider_result": {"outcome": "completed", "first_part_seconds": 200.0}})
        self.assertEqual(limit(1), 300.0)  # it has needed longer before an answer that did come
        self.assertEqual(limit(1, m=dataclasses.replace(model, timeouts_seconds={"no_progress": 30})), 30.0)

    def test_what_a_broken_off_reply_said_counts_as_an_outage_and_a_refusal_does_not(self) -> None:
        from integration.provider_adapters import ProviderCallResult
        from integration.provider_transport import _in_retry_words
        from runner.r3_policy import AttemptOutcome, classify_provider_attempt_outcome

        def judged(outcome: str, error: str, events: int) -> Any:
            msg = _in_retry_words(ProviderCallResult(outcome=outcome, http_status=200, events=events), error)
            return classify_provider_attempt_outcome(completed=False, has_content=False, http_status=200, error_message=msg)[0]

        said = "The stream was interrupted by a temporary service issue. Please retry your request."  # 26 Dec 2026, after 1,922 events
        self.assertEqual(judged("protocol_error", said, 1922), AttemptOutcome.TRANSIENT_FAILURE)
        self.assertEqual(judged("timeout", "The overall time limit for this request passed.", 5), AttemptOutcome.TRANSIENT_FAILURE)
        self.assertEqual(judged("protocol_error", "Your plan does not include this model.", 1), AttemptOutcome.BLOCKED_PROVIDER_RESTRICTION)
        self.assertEqual(judged("protocol_error", "Stopped: content_filter", 40), AttemptOutcome.BLOCKED_SAFETY_REFUSAL)

    def test_a_conversation_turn_streams_and_is_stored(self) -> None:
        op = self.configure()
        store = self.project(op)
        conv = store.create_conversation(project_id="p1", title="Hi")
        events: List[Dict[str, Any]] = []
        res = self.engine(op, store).run_conversation_turn(
            project_id="p1", conversation_id=conv["conversation_id"], owner_actor="local_owner",
            owner_message="Hello, what can you do?", allow_live_conversation=True, on_delta=events.append,
            workspace_dir=self.ws, include_workspace_context=False)
        self.assertTrue(res["dispatched_to_model"], res)
        self.assertEqual(res["reply_message"]["status"], "COMPLETED")
        self.assertEqual(res["reply_message"]["content_text"], "Hello from the mock provider.")
        self.assertGreater(len(events), 1)
        seqs = [e["event_seq"] for e in events]
        self.assertEqual(seqs, sorted(seqs))
        # one request in total, no retry, no second model behind the owner's back
        self.assertEqual(len(self.paid.posts()) + len(self.local.posts()), 1)

    def _say(self, eng: Any, store: ProjectStateStore, text: str) -> Dict[str, Any]:
        conv = store.create_conversation(project_id="p1", title="Hi")
        return eng.run_conversation_turn(project_id="p1", conversation_id=conv["conversation_id"], owner_actor="local_owner", owner_message=text,
                                         allow_live_conversation=True, workspace_dir=self.ws, include_workspace_context=False)

    def test_a_busy_provider_is_asked_again_by_itself(self) -> None:
        """27 Dec 2026: "can you open it" was answered with a raw HTTP 503."""
        op = self.configure()
        store = self.project(op)
        eng = self.engine(op, store)
        waits: List[float] = []

        def wait(seconds: float) -> None:
            waits.append(seconds)
            self.local.mode = "ok"

        eng.sleep_fn = wait
        self.local.mode = "http503"
        res = self._say(eng, store, "Hello, what can you do?")
        self.assertEqual((res["reply_message"]["status"], waits, len(self.local.posts())), ("COMPLETED", [2.0], 2))
        said = [e["payload"] for e in store.list_orchestrator_events("p1") if e["event_type"] == "PROVIDER_BUSY_TRYING_AGAIN"]
        self.assertEqual([p["message_id"] for p in said], [res["reply_message"]["message_id"]])
        self.local.mode = "http401"  # not busy: asking again would not help
        self.assertEqual((self._say(eng, store, "Hello again")["reply_message"]["status"], len(self.local.posts())), ("FAILED", 3))

    def test_the_architect_s_fallback_answers_after_three_tries(self) -> None:
        op = self.configure(sol_fallback={"provider": "local", "model_id": "llama-local"})
        store = self.project(op)
        eng = self.engine(op, store)
        waits: List[float] = []
        eng.sleep_fn = waits.append
        self.paid.mode = "http503"
        res = self._say(eng, store, "Architect, analyze the architecture deeply")
        reply = res["reply_message"]
        self.assertEqual((reply["status"], reply["sender_role"], reply["model_id"], waits), ("COMPLETED", "sol", "llama-local", [2.0, 6.0]))
        self.assertEqual((len(self.paid.posts()), len(self.local.posts())), (3, 1))

    def test_the_owner_can_stop_a_reply_while_it_streams(self) -> None:
        op = self.configure(luna_provider="paid", luna_model="mock-small")  # both roles on the paid provider
        store = self.project(op)
        self.paid.mode = self.local.mode = "slow"
        conv = store.create_conversation(project_id="p1", title="Hi")
        abort = threading.Event()
        hooks: List[Callable[[], None]] = []

        def on_delta(ev: Dict[str, Any]) -> None:
            if not abort.is_set():
                abort.set()
                for h in list(hooks):
                    h()

        t0 = time.monotonic()
        res = self.engine(op, store).run_conversation_turn(
            project_id="p1", conversation_id=conv["conversation_id"], owner_actor="local_owner",
            owner_message="Write a long answer.", allow_live_conversation=True, on_delta=on_delta,
            stream_abort_event=abort, register_cancel_hook=hooks.append, workspace_dir=self.ws,
            include_workspace_context=False)
        self.assertLess(time.monotonic() - t0, 6.0)
        self.assertNotEqual(res["reply_message"]["status"], "COMPLETED")
        self.assertEqual((len(self.paid.posts()), len(self.local.posts())), (1, 0))
        self.assertTrue(self.paid.client_gone.wait(5.0))  # the provider saw the connection close
        # The stopped request's charge is unknown on a paid provider: it blocks automatic work until the owner settles
        # it, never the owner's own next chat message.
        out = store.list_external_outcomes("p1")[0]
        self.assertEqual(out["outcome_status"], "UNRESOLVED_LIABILITY")
        self.assertEqual(store.list_blocking_liabilities("p1"), [out["outcome_id"]])
        self.paid.mode = self.local.mode = "ok"
        res2 = self.engine(op, store).run_conversation_turn(
            project_id="p1", conversation_id=conv["conversation_id"], owner_actor="local_owner",
            owner_message="Short answer, please.", allow_live_conversation=True, workspace_dir=self.ws,
            include_workspace_context=False)
        self.assertEqual(res2["reply_message"]["status"], "COMPLETED", res2)


# ---------------------------------------------------------------------------------------------------- Settings API


API = "/api/orchestrator"


class SettingsApiTests(unittest.TestCase):
    def _clock(self) -> float:
        return time.time()

    def setUp(self) -> None:
        env = mock.patch.dict(os.environ, {"LUNA_SOL_DISABLE_DESKTOP_NOTIFICATIONS": "1"})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("FLOODGATE_API_KEY", None)
        nap = NO_ARCHIVE.start()
        self.addCleanup(NO_ARCHIVE.stop)
        self._td = tempfile.TemporaryDirectory(prefix="provider_settings_")
        self.addCleanup(self._td.cleanup)
        self.root = Path(self._td.name)
        self.state_root = self.root / "s"
        self.state_root.mkdir()
        self.keyring = MemoryKeyringBackend()
        self.rt = OrchestratorRuntime(state_root=self.state_root, clock_fn=self._clock, allow_testclient=True,
                                      keyring=self.keyring, worker_spawner=lambda cmd, cwd: 4242, auto_preflight_enabled=False)
        self.rt.operator_boundary.ensure_key_initialized()
        app = FastAPI()
        app.include_router(create_orchestrator_router(lambda: self.rt))
        self.client = TestClient(app, base_url="http://127.0.0.1:8788")
        ipc = LauncherIpcServer(runtime=self.rt, bind_host="127.0.0.1", bind_port=8788)
        ipc.start()
        self.addCleanup(ipc.stop)
        self.csrf, self.priv, self.bkey = self._enroll()
        self.srv = MockProvider(require_key=KEY).__enter__()
        self.addCleanup(self.srv.__exit__)
        self.local = MockProvider().__enter__()
        self.addCleanup(self.local.__exit__)

    def _headers(self, csrf: Optional[str] = None) -> Dict[str, str]:
        h = {"Origin": "http://127.0.0.1:8788", "Sec-Fetch-Site": "same-origin"}
        if csrf:
            h["X-Orchestrator-CSRF"] = csrf
        return h

    def _enroll(self) -> Tuple[str, Any, str]:
        res = auto_enroll_first_launch_device(state_root=self.state_root, host="127.0.0.1", port=8788,
                                              keyring=self.keyring, clock_fn=self._clock)
        self.assertTrue(res["armed"], res)
        ch = self.client.post(f"{API}/auth/auto-enroll/challenge", headers=self._headers()).json()
        priv = ec.generate_private_key(ec.SECP256R1())
        spki = b64url_encode(priv.public_key().public_bytes(encoding=serialization.Encoding.DER,
                                                             format=serialization.PublicFormat.SubjectPublicKeyInfo))
        bkey = f"bkey_{os.urandom(16).hex()}"
        tr = build_browser_enroll_transcript(ch["device_id"], bkey, "http://127.0.0.1:8788", ch["enroll_nonce_b64"])
        done = self.client.post(f"{API}/auth/auto-enroll/complete", headers=self._headers(), json={
            "challenge_id": ch["challenge_id"], "device_id": ch["device_id"], "browser_key_id": bkey,
            "browser_public_key_spki_b64": spki, "pop_signature_b64": b64url_encode(priv.sign(tr, ec.ECDSA(hashes.SHA256())))})
        self.assertEqual(done.status_code, 200, done.text)
        return done.json()["csrf_token"], priv, bkey

    def _step_up(self, action: str, target: str) -> Dict[str, str]:
        ch = self.client.post(f"{API}/auth/step-up/challenge", json={"action": action, "target_id": target},
                              headers=self._headers(self.csrf)).json()
        tr = build_step_up_transcript(ch["challenge_id"], ch["action"], ch["target_id"], ch["origin"], ch["nonce_b64"])
        return {"challenge_id": ch["challenge_id"], "browser_key_id": self.bkey,
                "signature_b64": b64url_encode(self.priv.sign(tr, ec.ECDSA(hashes.SHA256())))}

    def _post(self, path: str, body: Dict[str, Any]):
        return self.client.post(f"{API}{path}", json=body, headers=self._headers(self.csrf))

    def _add(self, body: Dict[str, Any], target: str = "new"):
        return self._post("/intelligence/providers", {**body, "step_up": self._step_up("provider_configure", target)})

    def _assign(self, role: str, body: Dict[str, Any]):
        return self._post(f"/intelligence/roles/{role}", {**body, "step_up": self._step_up("role_assign", role)})

    def _setup_providers(self) -> None:
        r = self._add({"label": "Hosted", "adapter": "openai_chat", "base_url": self.srv.origin + "/v1",
                       "credential_source": "keyring", "api_key": KEY, "options": {"stream_usage": True}})
        self.assertEqual(r.status_code, 200, r.text)
        r = self._add({"label": "Local", "adapter": "openai_chat", "base_url": self.local.origin + "/v1",
                       "credential_source": "none", "billing": "none", "preset": "ollama"})
        self.assertEqual(r.status_code, 200, r.text)

    def test_a_fresh_installation_lists_presets_and_no_roles(self) -> None:
        r = self.client.get(f"{API}/intelligence/settings", headers=self._headers())
        self.assertEqual(r.status_code, 200, r.text)
        v = r.json()
        self.assertFalse(v["roles"]["luna"]["configured"])
        self.assertIn("ollama", [p["preset"] for p in v["presets"]])
        self.assertEqual(set(v["adapters"]), {"openai_chat", "anthropic_messages"})

    def test_changes_need_the_owners_confirmation(self) -> None:
        body = {"label": "Hosted", "adapter": "openai_chat", "base_url": self.srv.origin + "/v1", "credential_source": "none"}
        self.assertEqual(self._post("/intelligence/providers", body).status_code, 403)
        wrong = self._post("/intelligence/providers", {**body, "step_up": self._step_up("role_assign", "new")})
        self.assertEqual(wrong.status_code, 403)
        self.assertFalse(rc.config_path(self.state_root).exists())

    def test_first_run_saves_both_models_together_and_preserves_existing_roles(self) -> None:
        self._setup_providers()
        path = rc.config_path(self.state_root)
        before = path.read_bytes()
        body = {"provider_id": "local", "models": {"luna": {"model_id": "test-local"}, "sol": {"model_id": "test-local"}}}

        def setup(payload: Dict[str, Any]):
            return self._post("/intelligence/roles/setup", {**payload, "step_up": self._step_up("role_assign", "setup")})

        self.assertEqual(self._post("/intelligence/roles/setup", body).status_code, 403)
        invalid = {**body, "models": {"luna": {"model_id": "test-local"}, "sol": {"model_id": " "}}}
        self.assertEqual(setup(invalid).status_code, 400)
        self.assertEqual(path.read_bytes(), before)

        existing = self._assign("sol", {"provider_id": "hosted", "model": {"model_id": "existing"},
                                        "fallback": {"model_id": "existing-fallback"}})
        self.assertEqual(existing.status_code, 200, existing.text)
        before = path.read_bytes()
        self.assertEqual(setup(body).status_code, 409)
        self.assertEqual(path.read_bytes(), before)

        self.assertEqual(setup({**body, "models": {"luna": {"model_id": "test-local"}}}).status_code, 200)
        view = self.client.get(f"{API}/intelligence/settings", headers=self._headers()).json()
        self.assertEqual(view["roles"]["luna"]["model_id"], "test-local")
        self.assertEqual(view["roles"]["sol"]["fallback_model_id"], "existing-fallback")

    def test_first_run_uses_one_explicit_model_for_both_roles(self) -> None:
        self._setup_providers()
        payload = {"provider_id": "local", "models": {role: {"model_id": "test-local"} for role in ("luna", "sol")}}
        path = rc.config_path(self.state_root)
        for n in range(2):
            r = self._post("/intelligence/roles/setup", {**payload, "step_up": self._step_up("role_assign", "setup")})
            self.assertEqual(r.status_code, 200, r.text)
            for role in ("luna", "sol"):
                self.assertEqual(r.json()["settings"]["roles"][role]["model_id"], "test-local")
            if n == 0:
                stamp = path.stat().st_mtime_ns
            else:
                self.assertEqual(path.stat().st_mtime_ns, stamp)

    def test_configure_discover_assign_and_converse(self) -> None:
        self._setup_providers()
        self.assertFalse(KEY.encode() in rc.config_path(self.state_root).read_bytes())
        self.assertEqual(self.keyring.load_provider_credential(state_root=self.state_root, provider="p-hosted",
                                                               endpoint_origin=self.srv.origin), KEY)
        v = self.client.get(f"{API}/intelligence/settings", headers=self._headers()).json()
        self.assertEqual(v["credentials"], {"hosted": {"status": "keyring", "usable": True},
                                            "local": {"status": "not_required", "usable": True}})
        self.assertNotIn(KEY, json.dumps(v))
        models = self._post("/intelligence/providers/hosted/models", {}).json()
        self.assertTrue(models["ok"])
        self.assertEqual([m["model_id"] for m in models["models"]], ["mock-small", "mock-large"])
        self.assertEqual(self.srv.posts(), [])  # discovery never runs a model
        self.assertEqual(self._assign("sol", {"provider_id": "hosted", "model": {"model_id": "mock-large"}}).status_code, 200)
        r = self._assign("luna", {"provider_id": "local", "model": {"model_id": "llama-local"}})
        self.assertEqual(r.status_code, 200, r.text)
        roles = r.json()["settings"]["roles"]
        self.assertEqual((roles["sol"]["provider"], roles["sol"]["model_id"]), ("hosted", "mock-large"))
        self.assertEqual((roles["luna"]["provider"], roles["luna"]["cost_class"]), ("local", "free"))
        # an ordinary conversation, through the real product path, with no budget, cap or approval prompt
        ws = self.root / "ws"
        ws.mkdir()
        pdir = self.state_root / "projects" / "demo"
        pdir.mkdir(parents=True)
        store = ProjectStateStore(pdir / "orchestrator.db", enable_orchestrator_v2_schema=True, enforce_private_mode=True)
        store.create_or_load_project(project_id="demo", objective="", constraints=[], workspace_path=str(ws),
                                     active_luna_model="llama-local", active_sol_model="mock-large")
        self.rt.registry.register_project(project_id="demo", label="demo", workspace_path=ws, db_path=pdir / "orchestrator.db",
                                          state_dir=pdir, read_only_workspace=True)
        conv = self._post("/projects/demo/conversations", {"title": "Hi"}).json()["conversation"]
        r = self._post(f"/projects/demo/conversations/{conv['conversation_id']}/messages", {"content": "Hello, who are you?"})
        self.assertEqual(r.status_code, 200, r.text)
        sent = self.srv.posts() + self.local.posts()
        self.assertEqual(len(sent), 1, [p["path"] for p in sent])
        self.assertIn("Hello from the mock provider.", json.dumps(r.json()))
        # removing a provider a role still uses is refused; another one can go
        r = self._post("/intelligence/providers/hosted/remove", {"step_up": self._step_up("provider_disconnect", "hosted")})
        self.assertEqual(r.status_code, 400)
        self.assertIn("PROVIDER_IN_USE", r.text)

    def test_floodgate_lists_its_models_too_and_its_key_goes_nowhere_else(self) -> None:
        """26 Dec 2026: "Show models" was missing for FloodGate, so its models had to be typed."""
        from integration.provider_adapters import DiscoveredModel, DiscoveryResult, OpenAIChatAdapter

        origin = rc.endpoint_origin(rc.LEGACY_FLOODGATE_BASE_URL)
        doc = _doc([{"id": "floodgate", "label": "FloodGate", "adapter": "floodgate", "base_url": rc.LEGACY_FLOODGATE_BASE_URL,
                     "credential": {"source": "keyring", "required": True, "keyring_id": "floodgate", "bound_origin": origin}}], {})
        rc.write_operational_config(self.state_root, doc, boundary=self.rt.operator_boundary)
        self.rt.reload_operational_config()
        with mock.patch.object(OpenAIChatAdapter, "discover", return_value=DiscoveryResult(
                ok=True, http_status=200, models=[DiscoveredModel(model_id="glm-5.4", display_name="")])) as asked:
            r = self._post("/intelligence/providers/floodgate/models", {}).json()
            self.assertEqual((r["ok"], r["credential_status"], asked.call_count), (False, "not_configured", 0))  # no key: nothing sent
            with mock.patch("backend.kde_keyring.resolve_floodgate_api_key", return_value=(KEY, "kde_wallet")):
                r = self._post("/intelligence/providers/floodgate/models", {})
        self.assertEqual([m["model_id"] for m in r.json()["models"]], ["glm-5.4"])
        self.assertNotIn(KEY, r.text)
        sent = asked.call_args.kwargs
        self.assertEqual((sent["base_url"], sent["bound_origin"], sent["api_key"]), (rc.LEGACY_FLOODGATE_BASE_URL, origin, KEY))

    def test_moving_a_provider_to_another_address_never_takes_the_key_along(self) -> None:
        self._setup_providers()
        with MockProvider() as other:
            r = self._add({"provider_id": "hosted", "label": "Hosted", "adapter": "openai_chat",
                           "base_url": other.origin + "/v1", "credential_source": "keyring"}, target="hosted")
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["settings"]["credentials"]["hosted"]["status"], "endpoint_changed")
            self.assertIsNone(self.keyring.load_provider_credential(state_root=self.state_root, provider="p-hosted",
                                                                    endpoint_origin=self.srv.origin))  # old key removed
            models = self._post("/intelligence/providers/hosted/models", {}).json()
            self.assertFalse(models["ok"])
            self.assertEqual(other.requests, [])


if __name__ == "__main__":
    unittest.main()
