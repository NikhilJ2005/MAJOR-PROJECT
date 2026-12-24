"""The real provider client (LangChain + the OpenAI SDK) against a local stand-in for the model's API.

Every other test uses the fake model, so only these notice when an SDK upgrade breaks real builds.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from agent import llm

USAGE = {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5}


class ModelApi(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        base = {"id": "x", "created": 0, "model": body["model"]}
        if body.get("stream"):
            chunks = [{**base, "object": "chat.completion.chunk",
                       "choices": [{"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": None}]}
                      for text in ("hel", "lo")]
            chunks.append({**base, "object": "chat.completion.chunk", "choices": [], "usage": USAGE})
            kind = "text/event-stream"
            reply = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        else:
            kind = "application/json"
            reply = json.dumps({**base, "object": "chat.completion", "usage": USAGE, "choices": [
                {"index": 0, "message": {"role": "assistant", "content": "hello"}, "finish_reason": "stop"}]})
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(reply.encode())))
        self.end_headers()
        self.wfile.write(reply.encode())

    def log_message(self, *args) -> None:
        pass


@pytest.fixture
def provider(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), ModelApi)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    for name, value in {"llm_provider": "gemini", "llm_api_key": "test", "strong_model": "gemini-4-carbon",
                        "llm_base_url": f"http://127.0.0.1:{server.server_port}/v1"}.items():
        monkeypatch.setitem(llm.settings.__dict__, name, value)  # settings is a frozen dataclass
    yield llm.ProviderLLM()
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("role", ["strong", "cheap"])
def test_a_real_client_can_call_the_model(provider, role):
    text, usage = provider.complete(role, "system", "user")
    assert text == "hello" and usage.total_tokens == 5


def test_a_real_client_can_stream_the_reply(provider):
    pieces = []
    text, _ = provider.complete("strong", "system", "user", stream=pieces.append)
    assert text == "hello" and pieces == ["hel", "lo"]
