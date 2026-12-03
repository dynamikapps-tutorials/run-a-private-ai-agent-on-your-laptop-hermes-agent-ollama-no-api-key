"""Offline checks for tools/tool_check.py and tools/ollama_spy.py.

A fake Ollama server on 127.0.0.1 stands in for the real one, so these run
anywhere, with no model and no network.
"""
import importlib.util
import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tool_check = load("tool_check")
ollama_spy = load("ollama_spy")

# What a good model calls for each task in tool_check.TASKS
GOOD = {
    "sample-notes.": ("list_directory", {"path": "./sample-notes"}),
    "standup.md": ("read_file", {"path": "./sample-notes/2026-11-28-standup.md"}),
    "VS Code": ("memory", {"action": "add", "content": "Favourite editor is VS Code"}),
    "Ollama release": ("web_search", {"query": "Ollama release notes"}),
}


class FakeOllama(BaseHTTPRequestHandler):
    mode = "good"          # "good" = right tool calls, "text" = plain text replies
    seen: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeOllama.seen.append(body)
        task = body["messages"][-1]["content"]
        msg = {"role": "assistant", "content": ""}
        if FakeOllama.mode == "good":
            for key, (name, args) in GOOD.items():
                if key in task:
                    msg["tool_calls"] = [{"function": {"name": name, "arguments": args}}]
        else:
            msg["content"] = "I would list the files for you."
        out = json.dumps({"message": msg, "eval_count": 20, "eval_duration": 1_000_000_000,
                          "prompt_eval_count": 300}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


@pytest.fixture()
def fake_ollama():
    FakeOllama.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_judge_accepts_right_call_and_rejects_wrong_ones():
    want, check = "read_file", lambda a: a.get("path") == "notes.md"
    ok = {"message": {"tool_calls": [{"function": {"name": "read_file", "arguments": {"path": "notes.md"}}}]}}
    assert tool_check.judge(ok, want, check)[0]
    as_text = {"message": {"content": "Sure, here is the file"}}
    assert tool_check.judge(as_text, want, check) == (False, "no tool call, replied with text: 'Sure, here is the file'")
    wrong_tool = {"message": {"tool_calls": [{"function": {"name": "web_search", "arguments": {}}}]}}
    assert "instead of read_file" in tool_check.judge(wrong_tool, want, check)[1]
    string_args = {"message": {"tool_calls": [{"function": {"name": "read_file", "arguments": '{"path": "notes.md"}'}}]}}
    assert tool_check.judge(string_args, want, check)[0]
    broken_args = {"message": {"tool_calls": [{"function": {"name": "read_file", "arguments": "{oops"}}]}}
    assert "not JSON" in tool_check.judge(broken_args, want, check)[1]


def test_tokens_per_second():
    assert tool_check.tokens_per_second({"eval_count": 50, "eval_duration": 2_000_000_000}) == 25
    assert tool_check.tokens_per_second({}) is None


def test_filler_is_about_the_requested_size():
    text = tool_check.filler(1000)
    assert 3500 <= len(text) <= 4000   # about 4 characters per token


def test_good_model_passes_every_task(fake_ollama, capsys):
    rc = tool_check.main(["--model", "fake", "--host", fake_ollama, "--runs", "2"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "tool calls correct: 8/8 (100%)" in out
    assert "generation speed: 20.0 tokens/sec" in out
    # By default no num_ctx is sent, so the server's own default applies
    assert all("num_ctx" not in b["options"] for b in FakeOllama.seen)
    assert all(b["tools"] and b["stream"] is False for b in FakeOllama.seen)


def test_text_only_model_fails(fake_ollama, capsys):
    FakeOllama.mode = "text"
    try:
        rc = tool_check.main(["--model", "fake", "--host", fake_ollama, "--runs", "1"])
    finally:
        FakeOllama.mode = "good"
    assert rc == 1
    assert "tool calls correct: 0/4 (0%)" in capsys.readouterr().out


def test_num_ctx_and_padding_are_sent(fake_ollama):
    tool_check.main(["--model", "fake", "--host", fake_ollama, "--runs", "1",
                     "--num-ctx", "65536", "--pad-tokens", "2000"])
    body = FakeOllama.seen[0]
    assert body["options"]["num_ctx"] == 65536
    assert len(body["messages"][0]["content"]) > 7000


def test_spy_summarize_reads_model_and_num_ctx():
    body = json.dumps({"model": "qwen3.5-64k", "options": {"num_ctx": 65536},
                       "tools": [{}, {}], "messages": [{}, {}, {}]}).encode()
    info = ollama_spy.summarize("/v1/chat/completions", body)
    assert (info["model"], info["num_ctx"], info["tools"], info["messages"]) == ("qwen3.5-64k", 65536, 2, 3)
    assert ollama_spy.summarize("/api/tags", b"")["bytes"] == 0


def test_spy_forwards_requests_unchanged(fake_ollama, tmp_path, capsys):
    log = tmp_path / "spy.jsonl"
    upstream = fake_ollama
    handler = ollama_spy.make_handler(upstream, open(log, "a"))
    spy = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=spy.serve_forever, daemon=True).start()
    try:
        payload = {"model": "m", "options": {"num_ctx": 4096}, "tools": [], "stream": False,
                   "messages": [{"role": "user", "content": "List the files in the folder ./sample-notes."}]}
        req = urllib.request.Request(f"http://127.0.0.1:{spy.server_port}/api/chat",
                                     data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        reply = json.loads(urllib.request.urlopen(req, timeout=10).read())
    finally:
        spy.shutdown()
    assert reply["message"]["tool_calls"][0]["function"]["name"] == "list_directory"
    assert FakeOllama.seen[-1] == payload
    assert "model=m num_ctx=4096" in capsys.readouterr().out
    assert json.loads(log.read_text().splitlines()[0])["num_ctx"] == 4096
