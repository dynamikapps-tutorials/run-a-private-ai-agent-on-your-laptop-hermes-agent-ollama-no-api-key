# Hermes Agent + Ollama: a 100% local AI agent on a normal laptop

Run [Hermes Agent](https://github.com/NousResearch/hermes-agent) (Nous Research's
open-source agent) on your own computer with a local [Ollama](https://ollama.com)
model. No API key, no cloud model, no subscription. By the end it reads and
writes your files, remembers you between sessions, runs a custom "summarize my
notes" skill, and writes you a report every morning, with an optional Telegram
message.

Everything here was tested with **Hermes Agent v1.0.4** and **Ollama 0.40.22**
on a 16 GB Apple Silicon Mac (M1 Pro), both directly on macOS and with Hermes
in a Linux terminal (a Docker container) on that Mac talking to the Mac's Ollama. Commands marked
**(untested)** were written from the official docs but not run for this video.

## What's in this repo

| Path | What it is |
|------|------------|
| `HERMES_VERSION` | The pinned Hermes release and commit |
| `modelfiles/` | One Modelfile per RAM tier (8, 16, 32 GB), each with the 64K context fix, plus a "too small" one for the demo |
| `hermes/setup-local.sh` (`.ps1` for Windows) | Points Hermes at local Ollama and switches off every cloud path |
| `hermes/config.local.yaml` | The same settings as YAML, if you prefer editing the config by hand |
| `skills/summarise-notes/SKILL.md` | The custom skill from the video |
| `sample-notes/` | A small notes folder to try the skill on |
| `schedule/create-daily-report.sh` | Schedules the skill every morning at 7:00 |
| `scripts/no-internet-test.sh` | Proves the agent works with the internet blocked (macOS) |
| `tools/tool_check.py` | Tests whether a model makes correct tool calls before you give it to an agent |
| `tools/ollama_spy.py` | Shows every request the agent sends to Ollama |
| `TROUBLESHOOTING.md` | Context window, tool-call failures, slow model |

## Pinned version

Hermes changes fast (a release every few days), and its menus and config keys
change with it. This repo is pinned to:

```
v1.0.4  3158e0779add50282a6fa69e16e4eb2a26a9a623  (released 2026-12-13)
```

The install commands below install exactly that commit. Don't run
`hermes update` until you've finished the tutorial.

## 1. Will it run on your machine?

Check your RAM first:

```bash
# macOS
sysctl -n hw.memsize | awk '{print $1/1073741824 " GB"}'
# Linux (untested)
free -h
# Windows PowerShell (untested)
(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB
```

**The rule:** the model file should be at most about half your RAM, because the
model, its context window, your browser and the agent all share the same
memory. Hermes also needs a context window of **at least 64,000 tokens**, so
the model has to fit with that window on top.

| Your RAM | Model | Download | Modelfile | Status |
|----------|-------|----------|-----------|--------|
| 8 GB | `gemma4:e2b` | 4.6 GB | `modelfiles/Modelfile.8gb` | untested |
| **16 GB** | **`gemma4` (E4B)** | **6.6 GB** | **`modelfiles/Modelfile.16gb`** | **tested, used in the video** |
| 16 GB (alt) | `qwen3.5:9b` | 7.6 GB | `modelfiles/Modelfile.16gb-qwen` | tested: correct, but 10x slower on the test Mac |
| 32 GB | `gemma4:26b` | 18.7 GB | `modelfiles/Modelfile.32gb` | untested |
| 32 GB (alt) | `gemma4:31b` | 20.4 GB | edit `FROM` in `Modelfile.32gb` | untested |

Measured on the 16 GB test Mac (Gemma 4 E4B, 64K window): 3.6 GB of memory
used by Ollama, 34 tokens/sec writing, about 480 tokens/sec reading, about
5 s to load, 25-45 s for a typical one-step task.

## 2. Install Ollama and pull the model

```bash
# macOS: download the app from https://ollama.com/download, or:
brew install ollama            # (untested; the video uses the app)
# Linux (untested)
curl -fsSL https://ollama.com/install.sh | sh
# Windows (untested): download OllamaSetup.exe from https://ollama.com/download
```

Then pull the 16 GB model (about a 6.6 GB download, though `ollama list` may
show up to 9.6 GB. On a 44 MB/s connection a 7.6 GB pull took just under
3 minutes):

```bash
ollama pull gemma4
ollama list
```

## 3. The context-window fix (the one setting that breaks local agents)

Hermes sends a big system prompt plus the definitions of all its tools on every
turn: about 6,500 tokens before you've typed anything (Hermes 1.0 trimmed this
from about 9,000). Ollama loads
models with a much smaller window by default (4,096 tokens on the test Mac).

Hermes even asks Ollama for a bigger window, but over the OpenAI-compatible API
it uses (`/v1/chat/completions`) Ollama ignores that request. So with a plain
`gemma4` you get this:

```bash
hermes chat -m gemma4:latest -q "List the files in ./sample-notes" -Q
# The model server rejected this request as too large, but this conversation is
# only about 6,488 tokens — well under the 131,072-token window Hermes knows for
# gemma4:latest ...
```

Ollama's own error underneath: `the prompt is longer than the context length
currently available to the model`.

The fix is to bake the window into a model with a Modelfile:

```bash
ollama create gemma4-64k -f modelfiles/Modelfile.16gb
ollama show gemma4-64k --parameters     # num_ctx 65536
```

`Modelfile.16gb` is only two lines:

```
FROM gemma4:latest
PARAMETER num_ctx 65536
```

Why 65,536 and not 16,384? Hermes refuses anything under 64,000 tokens. On
v1.0.4 the screen only says "This conversation has grown too long", which is
misleading; the real reason is in Hermes' error log:

```bash
ollama create gemma4-too-small -f modelfiles/Modelfile.too-small
hermes chat -m gemma4-too-small -q "List the files in ./sample-notes" -Q
# ⚠️ This conversation has grown too long for me to read all at once. ...
grep "below the minimum" ~/.hermes/logs/errors.log | tail -1
# ValueError: Model gemma4-too-small has a context window of 16,384 tokens,
# which is below the minimum 64,000 required by Hermes Agent. ...
ollama rm gemma4-too-small
```

Check a model's tool calling before you give it to an agent (no Hermes needed):

```bash
python3 tools/tool_check.py --model gemma4-64k                       # small prompt
python3 tools/tool_check.py --model gemma4-64k --pad-tokens 11000    # agent-sized prompt: 12/12 on the test Mac
python3 tools/tool_check.py --model gemma4:latest --pad-tokens 11000 # default window: 0/4, HTTP 400
```

## 4. Install Hermes Agent (pinned)

The official one-line installer always installs the newest release. To get
exactly the version from the video, clone the release and run its own installer
with the commit pinned. Nothing here needs `sudo` on macOS.

**macOS / Linux / WSL2** (tested on macOS; Linux untested):

```bash
git clone --depth 1 --branch v1.0.4 https://github.com/NousResearch/hermes-agent.git ~/hermes-v1.0.4
bash ~/hermes-v1.0.4/scripts/install.sh \
  --commit 3158e0779add50282a6fa69e16e4eb2a26a9a623 \
  --non-interactive --skip-browser --skip-computer-use --no-gateway-service
```

It took about 2 minutes and 2.6 GB (its own Python, Node, ripgrep and ffmpeg,
all inside `~/.hermes`). `--no-gateway-service` keeps Hermes 1.0 from adding a
start-at-login background service; add `hermes gateway install` later if you
want the daily report to run while no terminal is open. On macOS, Hermes 1.0
still starts its background gateway on demand as a one-off launchd job
(`launchctl list | grep hermes` shows `com.nousresearch.hermes.runtime.…`); it
is not installed and never starts at login. It adds `~/.local/bin` to your PATH in `~/.zshrc` (or
`~/.bashrc`); open a new terminal, then:

```bash
hermes --version     # Hermes Agent v1.0.4
```

`--non-interactive` skips the setup wizard, which would otherwise push you
towards a cloud provider. On Linux the installer may ask for `sudo` once to
install `libatomic1` for Node.js (untested).

**Windows (PowerShell, untested):**

```powershell
git clone --depth 1 --branch v1.0.4 https://github.com/NousResearch/hermes-agent.git $HOME\hermes-v1.0.4
powershell -ExecutionPolicy Bypass -File $HOME\hermes-v1.0.4\scripts\install.ps1 `
  -Commit 3158e0779add50282a6fa69e16e4eb2a26a9a623 -NonInteractive -SkipBrowser -SkipComputerUse -NoGatewayService
```

The latest-version one-liners from the Hermes README, if you don't need the
pin: `curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash`
(macOS/Linux) or `iex (irm https://hermes-agent.nousresearch.com/install.ps1)`
(Windows).

## 5. Point Hermes at your local Ollama

```bash
bash hermes/setup-local.sh
# Windows (untested): powershell -ExecutionPolicy Bypass -File hermes\setup-local.ps1
```

This sets the model to `gemma4-64k` at `http://localhost:11434/v1` with no API
key, and switches off everything that could quietly reach a cloud service:
borrowing another app's login, the free cloud web-search fallback, update
checks, metrics, and the tools that need a cloud model (image generation,
text-to-speech, vision, browser, sub-agents). See `hermes/config.local.yaml`
for the exact keys.

**Prove it's local.** On macOS this script restarts Hermes inside a sandbox
that blocks the internet and only allows `localhost`, then asks the agent to
try the internet itself:

```bash
bash scripts/no-internet-test.sh     # macOS only
# 1) Internet from inside the sandbox (should be blocked): blocked
# 2) Ollama on localhost from inside the sandbox (should work): {"version":"0.40.19"}
# 3) Restarting the Hermes gateway inside the sandbox
# 4) ... curl: (7) Failed to connect to ollama.com port 443 ... OFFLINE
#    The markdown files found in ./sample-notes are: ...
hermes gateway stop      # back to normal; Hermes restarts it on the next chat
```

On any OS you can simply turn Wi-Fi off and run a `hermes chat` command. To see
every request Hermes makes, run `python3 tools/ollama_spy.py`, then
`hermes config set model.base_url http://127.0.0.1:11435/v1`. Each request
prints one line with the model and window, and all of them go to
127.0.0.1:11434. Set the URL back to `http://localhost:11434/v1` afterwards.

## 6. First tasks

Run these from the repo folder so `./sample-notes` exists:

```bash
hermes      # interactive chat; or one-shot:
hermes chat -q "Read ./sample-notes/2026-11-28-standup.md and write every item from its Next and Blocked sections to ./todo.md as a markdown checklist." -Q
cat todo.md
```

## 7. Teach it a skill

```bash
mkdir -p ~/.hermes/skills/productivity
cp -R skills/summarise-notes ~/.hermes/skills/productivity/
# Windows (untested): Copy-Item -Recurse skills\summarise-notes $env:LOCALAPPDATA\hermes\skills\productivity\
hermes skills list | grep summarise
hermes chat -q "/summarise-notes ./sample-notes" -Q
cat sample-notes/notes-brief.md
```

In the interactive chat, just type `/summarise-notes ./sample-notes`.

## 8. Memory across sessions

```bash
hermes chat -q "Please remember this for future sessions: my name is Alex, my notes live in ./sample-notes, and I want every report as short bullet points." -Q
cat ~/.hermes/memories/*.md; echo        # the facts it saved (v1.0.4 writes MEMORY.md)
hermes chat -q "What is my name, where do my notes live, and how do I like my reports?" -Q
```

Each `hermes chat -q` is a new session, so the second answer comes from
memory, not from the conversation.

## 9. Schedule the daily report, then Telegram

```bash
bash schedule/create-daily-report.sh       # every day at 07:00, writes reports/daily-notes-brief.md
hermes cron run daily-notes-report          # fire it once now (2-3 minutes on the test Mac)
cat reports/daily-notes-brief.md
hermes cron status                          # is the scheduler running?
```

Cron jobs run inside the Hermes gateway. It starts on its own while you use
Hermes, but to keep it running overnight, install it as a background
service (untested):

```bash
hermes gateway install     # macOS launchd / Linux systemd user service
hermes gateway status
```

**Telegram (untested in this build: needs your own bot).**

1. In Telegram, message [@BotFather](https://t.me/BotFather), send `/newbot`,
   pick a name and a username ending in `bot`. Copy the token it gives you.
2. Message [@userinfobot](https://t.me/userinfobot) to get your numeric user ID.
3. Put both in Hermes' own env file (`~/.hermes/.env`, Windows:
   `%LOCALAPPDATA%\hermes\.env`), never in this repo. `.env.example` shows the
   three lines:
   ```bash
   hermes config set TELEGRAM_BOT_TOKEN <your-token>
   hermes config set TELEGRAM_ALLOWED_USERS <your-user-id>
   hermes config set TELEGRAM_HOME_CHANNEL <your-user-id>
   ```
4. Restart the gateway, message your bot, then send the report there:
   ```bash
   hermes gateway restart
   hermes cron edit daily-notes-report --deliver telegram
   hermes cron run daily-notes-report
   ```

Until the token is set, a Telegram job does not run the model at all: Hermes
marks it `blocked_config` ("delivery platform 'telegram' has no gateway
credentials configured") and spends nothing. The model still runs locally. Only
the finished message travels through Telegram's servers.

## 10. Honest limits (measured on the 16 GB test Mac)

- **Speed (v1.0.4):** 20-40 s for a one-step task, about 1.5 min for the notes
  skill, 2-3 min for the scheduled report. The first turn after a
  reload is slower because the model has to read the ~6,500-token prompt.
- **Wrong but confident:** in one of six runs of the file task on v1.0.4, Gemma 4 wrote the checklist with literal `\n` characters
  instead of new lines. In an earlier
  run with every tool on, it wrote a broken script, saw an almost empty file,
  and still said "updated and verified". Always open the file.
- **Dates:** skill runs have headed the brief with the wrong date, one day off
  in either direction.
- **Made-up report:** in one of four runs of the scheduled report, the brief
  listed a design team, an OAuth change and a security audit. None of that is in
  the notes. Another run listed the proposal as still to do, though the notes say
  it was sent. Read the report before you act on it.
- **Memory pressure:** with Docker Desktop and another VM holding ~14 GB, the
  bigger `qwen3.5:9b` took 7 min 20 s for an answer Gemma 4 gave in 42 s. Close
  other heavy apps before you blame the model.
- **When to switch to a cloud model:** long multi-step jobs (10+ tool calls),
  anything where a wrong answer is costly, or when you need full web pages
  rather than snippets.

## Check the project (no Ollama or Hermes needed)

The tests check the Modelfiles (every tier at 64K, the demo one below the
minimum), the skill's format and tool names, that the config and both setup
scripts are local-only and set the same keys, that `.env.example` has no
values, and they run `tool_check.py` and `ollama_spy.py` against a fake Ollama
server.

<!-- reelez:setup -->
```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --quiet -r requirements-dev.txt
```
<!-- reelez:end -->

<!-- reelez:run -->
```bash
. .venv/bin/activate
python -m pytest -q
```
<!-- reelez:end -->

On Windows, activate with `.venv\Scripts\activate` instead.

## Licenses

This repo: MIT. Hermes Agent: MIT (Nous Research). Gemma 4: Apache 2.0.
Qwen 3.5: Apache 2.0.
