#!/usr/bin/env bash
# macOS only: run Hermes with the internet blocked and only localhost allowed.
# If the agent still answers, every model call stayed on this computer.
# (On any OS you can also just turn Wi-Fi off and run a hermes chat command.)
#
# Hermes runs its agent inside a background "gateway" process, so this script
# restarts that gateway inside the sandbox too, then asks the agent to try
# the internet itself.
#
#   bash scripts/no-internet-test.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
PROFILE="$HERE/no-internet.sb"
LOG="${TMPDIR:-/tmp}/hermes-no-internet-gateway.log"
TASK="${1:-First run this exact terminal command and show me its output: curl -sS -m 5 -o /dev/null https://ollama.com && echo ONLINE || echo OFFLINE . Then list the markdown files in ./sample-notes.}"

echo "1) Internet from inside the sandbox (should be blocked):"
if sandbox-exec -f "$PROFILE" curl -s -m 5 -o /dev/null https://ollama.com; then
  echo "   NOT blocked - stopping"; exit 1
fi
echo "   blocked"

echo "2) Ollama on localhost from inside the sandbox (should work):"
sandbox-exec -f "$PROFILE" curl -s -m 5 http://localhost:11434/api/version; echo

echo "3) Restarting the Hermes gateway inside the sandbox"
hermes gateway stop >/dev/null 2>&1 || true
nohup sandbox-exec -f "$PROFILE" hermes gateway run --quiet --idle-exit >"$LOG" 2>&1 &
for _ in $(seq 1 30); do
  hermes gateway status 2>/dev/null | grep -q "Gateway is running" && break
  sleep 1
done

echo "4) Hermes task, same sandbox (expect OFFLINE, then the file list):"
sandbox-exec -f "$PROFILE" hermes chat -q "$TASK" --oneshot

echo
echo "Done. Back to normal with: hermes gateway stop   (Hermes restarts it unsandboxed on the next chat)"
