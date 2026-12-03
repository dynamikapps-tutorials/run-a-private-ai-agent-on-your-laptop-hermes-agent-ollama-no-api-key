# Windows version of setup-local.sh. UNTESTED: written to match the tested
# macOS script line for line.
#
#   powershell -ExecutionPolicy Bypass -File hermes\setup-local.ps1
#   $env:MODEL = "qwen3.5-64k"; powershell -ExecutionPolicy Bypass -File hermes\setup-local.ps1
$ErrorActionPreference = "Stop"

$Model = if ($env:MODEL) { $env:MODEL } else { "gemma4-64k" }
$OllamaUrl = if ($env:OLLAMA_URL) { $env:OLLAMA_URL } else { "http://localhost:11434/v1" }

if (-not (Get-Command hermes -ErrorAction SilentlyContinue)) {
    Write-Error "hermes not found. Install it first (see README)."
}

hermes config set model.provider custom
hermes config set model.base_url $OllamaUrl
hermes config set model.default $Model
hermes config set auth.adopt_external_logins false
hermes config set web.keyless_fallback false
hermes config set updates.check false
hermes config set telemetry.shared_metrics.enabled false

foreach ($platform in @("cli", "telegram")) {
    hermes tools disable --platform $platform browser code_execution vision image_gen tts delegation computer_use connections
}

Write-Host ""
Write-Host "Done. Hermes now uses $Model at $OllamaUrl"
hermes config get model
