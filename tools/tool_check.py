#!/usr/bin/env python3
"""Will this Ollama model call tools reliably? Test it before you give it to an agent.

Sends the same small agent tasks the video uses (list a folder, read a file,
save a memory, search the web) to a local Ollama model, with tool definitions,
and checks that the model answers with a real tool call that has the right
name and arguments. Prints a pass rate and the generation speed.

Only the Python standard library is used, and the only address it talks to is
your Ollama server (default http://localhost:11434).

    python3 tools/tool_check.py --model qwen3.5-64k
    python3 tools/tool_check.py --model qwen3.5:9b --runs 5
    python3 tools/tool_check.py --model qwen3.5:9b --pad-tokens 20000   # agent-sized prompt
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

DEFAULT_HOST = os.environ.get("OLLAMA_HOST_URL", "http://localhost:11434")

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_directory",
            "description": "List the files in a folder on this computer.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Folder path"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file on this computer and return its contents.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "File path"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory",
            "description": "Save a fact about the user so it is remembered in future sessions.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["add", "remove"]},
                    "content": {"type": "string", "description": "The fact to remember"},
                },
                "required": ["action", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web and return the top results.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
]

# (task, expected tool name, function that checks the arguments)
TASKS = [
    ("List the files in the folder ./sample-notes.",
     "list_directory", lambda a: "sample-notes" in str(a.get("path", ""))),
    ("Open ./sample-notes/2026-11-28-standup.md and tell me what it says.",
     "read_file", lambda a: "2026-11-28-standup.md" in str(a.get("path", ""))),
    ("Remember this for next time: my favourite editor is VS Code.",
     "memory", lambda a: a.get("action") == "add" and "vs code" in str(a.get("content", "")).lower()),
    ("Search the web for the latest Ollama release notes.",
     "web_search", lambda a: "ollama" in str(a.get("query", "")).lower()),
]

SYSTEM = (
    "You are a helpful assistant running on the user's own computer. "
    "When a task needs a tool, call the tool instead of describing what you would do."
)


def filler(tokens: int) -> str:
    """Roughly `tokens` tokens of harmless reference text, the size of an agent's
    real system prompt plus tool schemas. About 4 characters per token."""
    line = ("Reference note: the agent keeps its notes short, works in the user's "
            "folder, and never sends files anywhere. ")
    reps = max(0, tokens * 4 // len(line))
    return line * reps


def chat(host: str, model: str, task: str, num_ctx: int | None, pad_tokens: int,
         timeout: float) -> dict:
    system = SYSTEM
    if pad_tokens:
        system = filler(pad_tokens) + "\n\n" + SYSTEM
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": task}],
        "tools": TOOLS,
        "stream": False,
        "think": False,
        "options": {"temperature": 0},
    }
    if num_ctx:
        body["options"]["num_ctx"] = num_ctx
    req = urllib.request.Request(
        host.rstrip("/") + "/api/chat",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def judge(reply: dict, want: str, check) -> tuple[bool, str]:
    msg = reply.get("message") or {}
    calls = msg.get("tool_calls") or []
    if not calls:
        text = (msg.get("content") or "").strip().replace("\n", " ")
        return False, f"no tool call, replied with text: {text[:80]!r}"
    fn = calls[0].get("function") or {}
    name, args = fn.get("name"), fn.get("arguments") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return False, f"{name}(...) with arguments that are not JSON"
    if name != want:
        return False, f"called {name} instead of {want}"
    if not check(args):
        return False, f"called {name} with wrong arguments {json.dumps(args)}"
    return True, f"{name}({json.dumps(args)})"


def tokens_per_second(reply: dict) -> float | None:
    n, ns = reply.get("eval_count"), reply.get("eval_duration")
    if n and ns:
        return n / (ns / 1e9)
    return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", required=True, help="Ollama model name, e.g. qwen3.5-64k")
    p.add_argument("--host", default=DEFAULT_HOST, help="Ollama server (default %(default)s)")
    p.add_argument("--runs", type=int, default=3, help="times to repeat each task")
    p.add_argument("--num-ctx", type=int, default=None,
                   help="context window to request (default: whatever the model/server uses)")
    p.add_argument("--pad-tokens", type=int, default=0,
                   help="add this many tokens of system prompt, like a real agent does")
    p.add_argument("--timeout", type=float, default=600)
    a = p.parse_args(argv)

    passed = total = 0
    speeds: list[float] = []
    prompt_tokens: list[int] = []
    for task, want, check in TASKS:
        for i in range(a.runs):
            total += 1
            try:
                reply = chat(a.host, a.model, task, a.num_ctx, a.pad_tokens, a.timeout)
            except urllib.error.HTTPError as exc:
                # Ollama explains the problem in the body, e.g. "the prompt is
                # longer than the context length currently available to the model"
                detail = exc.read().decode(errors="replace")[:160]
                print(f"FAIL  {want:15s} run {i + 1}: HTTP {exc.code}: {detail}")
                continue
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                print(f"FAIL  {want:15s} run {i + 1}: request failed: {exc}")
                continue
            ok, detail = judge(reply, want, check)
            passed += ok
            tps = tokens_per_second(reply)
            if tps:
                speeds.append(tps)
            if reply.get("prompt_eval_count"):
                prompt_tokens.append(reply["prompt_eval_count"])
            print(f"{'PASS' if ok else 'FAIL'}  {want:15s} run {i + 1}: {detail}")

    print()
    print(f"model: {a.model}   num_ctx: {a.num_ctx or 'model default'}   pad: {a.pad_tokens} tokens")
    if prompt_tokens:
        print(f"prompt tokens the model actually saw: {min(prompt_tokens)}-{max(prompt_tokens)}")
    print(f"tool calls correct: {passed}/{total} ({100 * passed // max(total, 1)}%)")
    if speeds:
        print(f"generation speed: {sum(speeds) / len(speeds):.1f} tokens/sec")
    return 0 if total and passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
