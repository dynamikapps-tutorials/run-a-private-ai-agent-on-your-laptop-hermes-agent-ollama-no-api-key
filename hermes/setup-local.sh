#!/usr/bin/env bash
# Point Hermes Agent at your local Ollama and switch off everything that could
# reach a cloud model. Safe to run more than once.
#
#   bash hermes/setup-local.sh                 # uses gemma4-64k
#   MODEL=qwen3.5-64k bash hermes/setup-local.sh
set -euo pipefail

MODEL="${MODEL:-gemma4-64k}"
OLLAMA_URL="${OLLAMA_URL:-http://localhost:11434/v1}"

command -v hermes >/dev/null || { echo "hermes not found. Install it first (see README)."; exit 1; }

# 1. The model: Ollama's OpenAI-compatible endpoint on this computer. No API key.
hermes config set model.provider custom
hermes config set model.base_url "$OLLAMA_URL"
hermes config set model.default "$MODEL"

# 2. Never borrow another app's login (Hermes can reuse other coding tools'
#    cloud sign-ins when it has none of its own). Local means local.
hermes config set auth.adopt_external_logins false

# 3. No keyless cloud web search fallback. Web search only works if you run
#    SearXNG yourself (see searxng/), otherwise it is simply unavailable.
hermes config set web.keyless_fallback false

# 4. No update checks or usage metrics leaving the machine.
hermes config set updates.check false
hermes config set telemetry.shared_metrics.enabled false

# 5. Fewer tools = a smaller prompt and fewer wrong turns for a small model.
#    These either need a cloud service or confuse 8B models. Turn any back on
#    later with: hermes tools enable <name>
for platform in cli telegram; do
  hermes tools disable --platform "$platform" \
    browser code_execution vision image_gen tts delegation computer_use connections
done

echo
echo "Done. Hermes now uses $MODEL at $OLLAMA_URL"
hermes config get model
