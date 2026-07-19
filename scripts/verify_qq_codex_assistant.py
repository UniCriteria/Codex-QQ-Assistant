#!/usr/bin/env python3
"""Verify a macOS/Linux QQ Codex assistant installation without exposing secrets."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


REQUIRED = (
    "QQ_NOTIFY_PROVIDER",
    "QQ_ONEBOT_BASE_URL",
    "QQ_ONEBOT_ACCESS_TOKEN",
    "QQ_GROUP_ID",
    "QQ_CODEX_GROUP_IDS",
    "QQ_ASSISTANT_NAME",
    "QQ_ASSISTANT_PERSONA",
    "QQ_NAPCAT_CONFIG_FILE",
)


def config_home() -> Path:
    value = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return Path(value).expanduser().resolve() if value else Path.home() / ".config"


def environment_file() -> Path:
    explicit = os.environ.get("QQ_ASSISTANT_ENV_FILE", "").strip()
    return Path(explicit).expanduser().resolve() if explicit else config_home() / "qq-codex-assistant" / "environment.json"


def load_environment(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    values = {str(key): str(value) for key, value in data.items() if isinstance(value, str)}
    for key, value in values.items():
        if key.startswith("QQ_"):
            os.environ.setdefault(key, value)
    return values


def service_python(env_path: Path) -> Path:
    candidate = env_path.parent / "venv" / "bin" / "python"
    return candidate if candidate.is_file() else Path(sys.executable).resolve()


def service_status() -> tuple[bool, str]:
    if sys.platform == "darwin":
        result = subprocess.run(
            ["launchctl", "print", f"gui/{os.getuid()}/com.codex.qq-responder"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return result.returncode == 0, "LaunchAgent loaded" if result.returncode == 0 else "LaunchAgent not loaded"
    if sys.platform == "linux" and shutil.which("systemctl"):
        enabled = subprocess.run(
            ["systemctl", "--user", "is-enabled", "--quiet", "codex-qq-responder.service"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode == 0
        active = subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", "codex-qq-responder.service"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode == 0
        return enabled and active, f"systemd user service enabled={str(enabled).lower()}, active={str(active).lower()}"
    return False, "Unsupported platform or service manager unavailable"


def check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "ok": ok, "detail": detail}


def run() -> dict[str, Any]:
    env_path = environment_file()
    values = load_environment(env_path)
    checks: list[dict[str, Any]] = []
    missing = [name for name in REQUIRED if not values.get(name, "").strip()]
    mode_ok = False
    try:
        mode_ok = env_path.is_file() and (env_path.stat().st_mode & 0o077) == 0
    except OSError:
        pass
    checks.append(check(
        "Persisted environment",
        not missing and mode_ok,
        "Required variables configured and file permissions restricted; values hidden"
        if not missing and mode_ok else "Missing required names or environment file permissions are too broad",
    ))

    python = service_python(env_path)
    checks.append(check("Python", python.is_file(), f"Available: {python}" if python.is_file() else "Not found"))
    if python.is_file():
        dependency = subprocess.run(
            [str(python), "-c", "import websocket"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode == 0
        checks.append(check("websocket-client", dependency, "Available" if dependency else "Not installed"))

    codex_value = values.get("QQ_CODEX_COMMAND", "")
    codex_ok = bool(codex_value and (Path(codex_value).is_file() or shutil.which(codex_value)))
    checks.append(check("Codex CLI", codex_ok, "Available" if codex_ok else "Not found"))

    napcat_ok = False
    napcat_detail = "NapCat config file is missing or unreadable"
    napcat_path = Path(values.get("QQ_NAPCAT_CONFIG_FILE", ""))
    try:
        napcat = json.loads(napcat_path.read_text(encoding="utf-8"))
        servers = napcat.get("network", {}).get("httpServers", [])
        endpoint = next(
            (item for item in servers if isinstance(item, dict) and item.get("name") == "Codex QQ Assistant"),
            None,
        )
        napcat_ok = bool(
            endpoint
            and endpoint.get("enable")
            and endpoint.get("enableWebsocket")
            and endpoint.get("token") == values.get("QQ_ONEBOT_ACCESS_TOKEN")
        )
        napcat_detail = "Endpoint, WebSocket, and token match; value hidden" if napcat_ok else "Endpoint missing, disabled, or token mismatch"
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError):
        pass
    checks.append(check("NapCat OneBot 11", napcat_ok, napcat_detail))

    codex_home = Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser().resolve()
    skill = codex_home / "skills" / "qq-codex-assistant"
    responder = skill / "scripts" / "qq_codex_responder.py"
    skill_ok = (skill / "SKILL.md").is_file() and responder.is_file()
    checks.append(check("Codex skill", skill_ok, "Installed" if skill_ok else "Installation incomplete"))

    service_ok, service_detail = service_status()
    checks.append(check("Background service", service_ok, service_detail))

    if python.is_file() and skill_ok and not missing:
        result = subprocess.run(
            [str(python), str(responder), "--check-config"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={**os.environ, **values},
        )
        checks.append(check(
            "Responder config check",
            result.returncode == 0,
            "Passed" if result.returncode == 0 else "Failed; run responder --check-config for a safe error",
        ))

    return {
        "ok": all(item["ok"] for item in checks),
        "platform": "macOS" if sys.platform == "darwin" else "Linux",
        "checks": checks,
        "secretsDisplayed": False,
        "liveMessageSent": False,
    }


def main() -> int:
    result = run()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
