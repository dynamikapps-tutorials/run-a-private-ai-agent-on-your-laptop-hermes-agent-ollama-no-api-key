# Troubleshooting

Tested with Hermes Agent v0.23.5 and Ollama 0.40.19 on a 16 GB Apple Silicon
Mac. Every error message below was seen while building this repo.

## 1. Context window

### "The server rejected the request as too large, but it is only ~9,081 tokens against a 131,072-token window"

What happened: you used a model straight from `ollama pull` (for example
`gemma4:latest`). Hermes asked Ollama for the model's full window (131,072
tokens), but Ollama ignores that request on the OpenAI-compatible endpoint
Hermes uses and loads the model with its small default window (4,096 tokens on
the test Mac). Hermes' first message alone is about 9,000-10,000 tokens.

Ollama's own error, if you call it directly:
`the prompt is longer than the context length currently available to the model`.

Fix: build a model with the window baked in, and use that name.

```bash
ollama create gemma4-64k -f modelfiles/Modelfile.16gb
hermes config set model.default gemma4-64k
ollama ps          # CONTEXT column should say 65536 once the model is loaded
```

### "Model ... has a context window of 16,384 tokens, which is below the minimum 64,000 required by Hermes Agent"

Hermes refuses windows under 64,000 tokens. Use `PARAMETER num_ctx 65536`
(every Modelfile in `modelfiles/` does), not 8K, 16K or 32K. Small models whose
maximum is below 64K (for example `qwen2.5:0.5b`, 32K) can't be used with
Hermes at all.

### Other ways to set the window (untested here)

- Server-wide: start Ollama with `OLLAMA_CONTEXT_LENGTH=65536 ollama serve`
  (or set that variable for the Ollama app). This affects every model.
- Hermes' own `model.ollama_num_ctx` setting does not help on its own: it is
  sent in the request, and Ollama's `/v1` endpoint ignores it.

### How much memory does 64K cost?

On the test Mac, `ollama ps` showed Gemma 4 E4B at 3.3 GB with a 4K window and
3.6 GB with a 64K window. Qwen 3.5 9B used 7.6 GB at 64K.

## 2. Tool-call failures

### Check the model before blaming Hermes

```bash
python3 tools/tool_check.py --model gemma4-64k --pad-tokens 11000
```

Results on the test Mac (4 tasks x 3 runs unless noted):

| Model | Small prompt | Agent-sized prompt (11K tokens) |
|-------|--------------|----------------------------------|
| `gemma4:latest` (default window) | 12/12 | 0/4, HTTP 400 (window too small) |
| `gemma4-64k` | - | 12/12 |
| `qwen3.5:9b` | 12/12 | not finished, too slow under memory pressure |
| `qwen2.5:0.5b` | 9/12 | - (32K max, Hermes refuses it) |

### The model says it did something, but it didn't

Seen twice with Gemma 4:

- It wrote a Python script to do a simple job, the script had a bug, the file
  came out almost empty, and the model still answered "updated and verified".
- It wrote a checklist with literal `\n` characters instead of new lines
  (1 run in 6).

What helps:

- Turn off tools a small model doesn't need: `bash hermes/setup-local.sh`
  disables code execution, sub-agents, browser, vision and others. After that,
  the file task passed 5 of 6 runs.
- Ask for one clear step at a time, and name the file and the format.
- Check the result yourself (`cat todo.md`), or end the prompt with
  "then read the file back and show me its contents".
- For memory: if it says "I'll remember that" but `~/.hermes/memories/USER.md`
  is empty, ask explicitly: "use the memory tool to save ...".

### "BLOCKED: execute_code runs arbitrary local Python ... Single-query mode (-q) runs without a user present"

`hermes chat -q` can't approve risky tools for you. Either use the interactive
`hermes` chat, or keep `code_execution` disabled (setup-local.sh does) so the
model uses the file tools instead.

### Raw JSON like `{"name": "web_search", ...}` printed as the answer

The model or the server isn't producing real tool calls. Check the model with
`tools/tool_check.py`, and make sure `ollama show <model>` lists `tools`
under Capabilities.

### Web search answers are out of date

SearXNG only returns search snippets, and `web_extract` (reading the full page)
needs a cloud provider, so Hermes answers from snippets. On the test Mac it
answered "0.40.18" for the latest Ollama while 0.40.19 was installed. Ask for
the link and check it.

### Web search says SearXNG is not configured

```bash
curl -s "http://127.0.0.1:8888/search?q=test&format=json" | head -c 200   # must be JSON, not 403
hermes config set SEARXNG_URL http://127.0.0.1:8888
hermes config set web.search_backend searxng
```

A `403` means JSON output is off: check `searxng/settings.yml` is mounted.
If `docker compose up` stops with "run export SEARXNG_SECRET=...", run that
export first.

## 3. Slow model

### Numbers from the test Mac (16 GB M1 Pro, Gemma 4 E4B, 64K window)

| What | Time |
|------|------|
| Install Hermes (pinned) | 2 min 4 s, 2.9 GB |
| Pull a 7.6 GB model | 2 min 52 s (44 MB/s) |
| Load the model | about 5 s |
| Read the prompt (prefill) | about 480 tokens/sec, so ~20 s for Hermes' first 10K-token turn |
| Write the answer | about 34 tokens/sec |
| One-step task (list or read a file) | 25-45 s |
| Notes skill (9 tool calls) | 75-95 s |
| Scheduled daily report | about 2 min |

### It sits there for minutes before answering

That is the model reading Hermes' ~10,000-token prompt, not a hang. What
helps:

- Close other heavy apps. The test Mac had Docker Desktop and another VM
  holding about 14 GB, and `qwen3.5:9b` (7.6 GB) then read prompts at only
  60-130 tokens/sec: 7 min 20 s for a first answer that Gemma 4 gave in 42 s.
- Keep the model loaded between runs: `OLLAMA_KEEP_ALIVE=24h` for the Ollama
  server (untested here), or just reuse the same session.
- Use a smaller model or the model from your RAM row in the README table.
- Trim the prompt: `hermes prompt-size` shows what is sent every turn; disable
  toolsets you don't use with `hermes tools disable <name>`.
- Give slow machines more time: `HERMES_API_TIMEOUT=1800` in `~/.hermes/.env`.

### Check what is happening

```bash
ollama ps                                   # loaded model, size, CONTEXT, CPU/GPU
tail -f ~/.ollama/logs/server.log           # macOS: "Prompt processing progress" lines
python3 tools/ollama_spy.py                 # every request Hermes sends, with num_ctx
```

## 4. Scheduled jobs and Telegram

- `hermes cron status` must say "Gateway is running". Agent jobs only run
  inside the gateway; install it as a service with `hermes gateway install`
  so it survives restarts (untested here).
- `"2m"` as a schedule means every 2 minutes, not once. Use `"in 2m"` for a
  one-off test, and `hermes cron remove <name>` when you're done.
- `blocked_config: delivery platform 'telegram' has no gateway credentials
  configured`: the bot token isn't set yet. The job didn't run the model and
  cost nothing. Set the token (README step 9) or use `--deliver local`.
- Removing a job also deletes its saved output under `~/.hermes/cron/output/`.
  Have the prompt save the report to a file of your own (the schedule script
  does).
