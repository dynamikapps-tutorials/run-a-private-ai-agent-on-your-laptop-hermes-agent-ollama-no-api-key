#!/usr/bin/env python3
"""See every request your agent sends to Ollama.

A tiny pass-through proxy: point Hermes at http://127.0.0.1:11435/v1 instead of
http://localhost:11434/v1 and this prints one line per request (model, num_ctx,
number of tools, prompt size) before forwarding it, unchanged, to Ollama. Handy
for proving that every model call stays on this machine, and for checking which
context window the agent really asks for.

    python3 tools/ollama_spy.py                 # listen on 11435, forward to 11434
    python3 tools/ollama_spy.py --log spy.jsonl # also save one JSON line per request

Standard library only. It listens on 127.0.0.1 only.
"""
from __future__ import annotations

import argparse
import http.client
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HOP_HEADERS = {"connection", "keep-alive", "transfer-encoding", "te", "trailer",
               "upgrade", "proxy-authorization", "proxy-authenticate", "host",
               "content-length"}


def summarize(path: str, body: bytes) -> dict:
    info: dict = {"time": time.strftime("%H:%M:%S"), "path": path, "bytes": len(body)}
    try:
        data = json.loads(body) if body else {}
    except ValueError:
        return info
    if not isinstance(data, dict):
        return info
    info["model"] = data.get("model") or data.get("name")  # /api/show sends "name"
    opts = data.get("options") or {}
    info["num_ctx"] = opts.get("num_ctx")
    info["tools"] = len(data.get("tools") or [])
    info["messages"] = len(data.get("messages") or [])
    return info


def make_handler(upstream: str, log_file):
    up = urlparse(upstream)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # quiet the default access log
            pass

        def _forward(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            info = summarize(self.path, body)
            line = (f"[{info['time']}] {self.command} {info['path']} model={info.get('model')} "
                    f"num_ctx={info.get('num_ctx')} tools={info.get('tools')} "
                    f"messages={info.get('messages')} bytes={info['bytes']} -> {up.netloc}")
            print(line, flush=True)
            if log_file:
                log_file.write(json.dumps(info) + "\n")
                log_file.flush()

            conn = http.client.HTTPConnection(up.hostname, up.port or 80, timeout=3600)
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_HEADERS}
            headers["Host"] = up.netloc
            if body:
                headers["Content-Length"] = str(len(body))
            conn.request(self.command, self.path, body=body or None, headers=headers)
            resp = conn.getresponse()

            self.send_response(resp.status, resp.reason)
            for k, v in resp.getheaders():
                if k.lower() not in HOP_HEADERS:
                    self.send_header(k, v)
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                chunk = resp.read1(65536) if hasattr(resp, "read1") else resp.read(65536)
                if not chunk:
                    break
                self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
            conn.close()
            self.close_connection = True

        do_GET = do_POST = do_HEAD = do_DELETE = do_PUT = _forward

    return Handler


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--port", type=int, default=11435)
    p.add_argument("--upstream", default="http://127.0.0.1:11434")
    p.add_argument("--log", default=None, help="append one JSON line per request to this file")
    a = p.parse_args(argv)
    log_file = open(a.log, "a", encoding="utf-8") if a.log else None
    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(a.upstream, log_file))
    print(f"ollama_spy listening on http://127.0.0.1:{a.port} -> {a.upstream}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
