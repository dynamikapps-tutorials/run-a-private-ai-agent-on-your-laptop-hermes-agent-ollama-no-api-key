"""Offline checks that the configs, Modelfiles, skill and scripts are the ones
the video uses, so a typo can't slip in. No Ollama or Hermes needed."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
HERMES_MIN_CONTEXT = 64_000          # Hermes Agent refuses anything smaller
PINNED_VERSION = "v0.23.5"
PINNED_COMMIT = "a428f5344f777ccafe389c79d5b09384abef1437"


def modelfile(name):
    text = (ROOT / "modelfiles" / name).read_text()
    base = re.search(r"^FROM (\S+)$", text, re.M).group(1)
    ctx = int(re.search(r"^PARAMETER num_ctx (\d+)$", text, re.M).group(1))
    return base, ctx


@pytest.mark.parametrize("name,base", [
    ("Modelfile.8gb", "gemma4:e2b"),
    ("Modelfile.16gb", "gemma4:latest"),
    ("Modelfile.16gb-qwen", "qwen3.5:9b"),
    ("Modelfile.32gb", "gemma4:26b"),
])
def test_every_tier_meets_the_hermes_minimum(name, base):
    got_base, ctx = modelfile(name)
    assert got_base == base
    assert ctx >= HERMES_MIN_CONTEXT
    assert ctx == 65536


def test_the_demo_modelfile_is_too_small_on_purpose():
    _, ctx = modelfile("Modelfile.too-small")
    assert ctx < HERMES_MIN_CONTEXT
    # Must not overwrite a model people may already have under a common name
    assert "gemma4-too-small" in (ROOT / "modelfiles" / "Modelfile.too-small").read_text()


def test_skill_frontmatter():
    text = (ROOT / "skills" / "summarise-notes" / "SKILL.md").read_text()
    front = yaml.safe_load(text.split("---")[1])
    assert front["name"] == "summarise-notes"
    assert len(front["description"]) <= 60          # Hermes' house limit
    assert front["metadata"]["hermes"]["requires_toolsets"] == ["file"]
    for tool in ("search_files", "read_file", "write_file"):
        assert f"`{tool}`" in text                  # the real Hermes tool names
    for heading in ("## When to Use", "## Procedure", "## Pitfalls", "## Verification"):
        assert heading in text


def test_sample_notes_have_the_facts_the_video_checks():
    notes = {p.name: p.read_text() for p in (ROOT / "sample-notes").iterdir()}
    assert sum(n.endswith(".md") for n in notes) == 4
    assert "shopping.txt" in notes                  # the skill must skip it
    standup = notes["2026-11-28-standup.md"]
    assert "Renew the domain" in standup and "Waiting on Sam" in standup


def test_config_reference_is_local_only():
    cfg = yaml.safe_load((ROOT / "hermes" / "config.local.yaml").read_text())
    assert cfg["model"]["provider"] == "custom"
    assert cfg["model"]["base_url"] == "http://localhost:11434/v1"
    assert "api_key" not in cfg["model"]
    assert cfg["auth"]["adopt_external_logins"] is False
    assert cfg["web"]["keyless_fallback"] is False
    assert cfg["telemetry"]["shared_metrics"]["enabled"] is False
    assert cfg["updates"]["check"] is False


def test_setup_scripts_set_the_same_keys():
    sh = (ROOT / "hermes" / "setup-local.sh").read_text()
    ps1 = (ROOT / "hermes" / "setup-local.ps1").read_text()
    keys = ["model.provider custom", "model.base_url", "model.default",
            "auth.adopt_external_logins false", "web.keyless_fallback false",
            "updates.check false", "telemetry.shared_metrics.enabled false"]
    for key in keys:
        assert key in sh, key
        assert key in ps1, key
    disabled = "browser code_execution vision image_gen tts delegation computer_use connections"
    assert disabled in sh and disabled in ps1
    assert 'MODEL="${MODEL:-gemma4-64k}"' in sh


def test_env_example_has_no_values_for_secrets():
    env = (ROOT / ".env.example").read_text()
    pairs = dict(line.split("=", 1) for line in env.splitlines()
                 if line and not line.startswith("#"))
    for key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_ALLOWED_USERS", "TELEGRAM_HOME_CHANNEL"):
        assert pairs[key] == "", key
    assert ".env" in (ROOT / ".gitignore").read_text().splitlines()


def test_searxng_is_local_and_pinned():
    compose = yaml.safe_load((ROOT / "searxng" / "docker-compose.yml").read_text())
    svc = compose["services"]["searxng"]
    assert re.fullmatch(r"searxng/searxng:\d{4}\.\d+\.\d+-[0-9a-f]+", svc["image"])
    assert svc["ports"] == ["127.0.0.1:8888:8080"]
    settings = yaml.safe_load((ROOT / "searxng" / "settings.yml").read_text())
    assert "json" in settings["search"]["formats"]
    assert "secret_key" not in settings.get("server", {})


def test_schedule_script_creates_a_local_job_first():
    sh = (ROOT / "schedule" / "create-daily-report.sh").read_text()
    assert "--deliver local" in sh
    assert "--skill summarise-notes" in sh
    assert "--name daily-notes-report" in sh
    assert 'SCHEDULE="${SCHEDULE:-0 7 * * *}"' in sh


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash not installed")
@pytest.mark.parametrize("script", ["hermes/setup-local.sh", "schedule/create-daily-report.sh",
                                    "scripts/no-internet-test.sh"])
def test_shell_scripts_parse(script):
    subprocess.run(["bash", "-n", str(ROOT / script)], check=True)


def test_pinned_version_is_the_same_everywhere():
    pin = (ROOT / "HERMES_VERSION").read_text().split()
    assert pin[:2] == [PINNED_VERSION, PINNED_COMMIT]
    readme = (ROOT / "README.md").read_text()
    assert PINNED_VERSION in readme and PINNED_COMMIT in readme
