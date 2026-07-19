#!/usr/bin/env python3
"""Install the QQ Codex assistant on macOS or Linux."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import plistlib
import secrets
import shutil
import subprocess
import sys
import venv
from pathlib import Path
from typing import Any


SERVICE_NAME = "codex-qq-responder"
LAUNCHD_LABEL = "com.codex.qq-responder"


class InstallError(RuntimeError):
    pass


def fail(message: str) -> None:
    raise InstallError(message)


def expanded_path(value: str) -> Path:
    return Path(os.path.expandvars(value)).expanduser().resolve()


def require_text(data: dict[str, Any], name: str) -> str:
    value = str(data.get(name, "")).strip()
    if not value:
        fail(f"Configuration item {name} is missing")
    return value


def require_numeric_id(data: dict[str, Any], name: str) -> str:
    value = require_text(data, name)
    if not value.isdigit() or not 5 <= len(value) <= 20:
        fail(f"Configuration item {name} must be a 5-20 digit ID")
    return value


def id_list(data: dict[str, Any], name: str, *, required: bool) -> list[str]:
    raw = data.get(name, [])
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        fail(f"Configuration item {name} must be an array")
    values = list(dict.fromkeys(str(item).strip() for item in raw if str(item).strip()))
    if required and not values:
        fail(f"Configuration item {name} needs at least one numeric ID")
    if any(not value.isdigit() or not 5 <= len(value) <= 20 for value in values):
        fail(f"Configuration item {name} contains an invalid numeric ID")
    return values


def config_home() -> Path:
    configured = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return expanded_path(configured) if configured else Path.home() / ".config"


def environment_file() -> Path:
    return config_home() / "qq-codex-assistant" / "environment.json"


def read_existing_environment(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InstallError(f"Existing environment file cannot be read: {path}") from exc
    if not isinstance(data, dict):
        fail(f"Existing environment file must be a JSON object: {path}")
    return {str(key): str(value) for key, value in data.items() if isinstance(value, str)}


def write_private_json(path: Path, data: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(path)
    path.chmod(0o600)


def backup_path(path: Path) -> Path:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.name}.bak-{stamp}")
    sequence = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak-{stamp}-{sequence}")
        sequence += 1
    return candidate


def configure_napcat(config: dict[str, Any], source_skill: Path, token: str) -> tuple[Path, str]:
    bot_qq = require_numeric_id(config, "botQq")
    directory = expanded_path(require_text(config, "napcatConfigDir"))
    if not directory.is_dir():
        fail(f"NapCat config directory does not exist: {directory}")
    host = str(config.get("onebotHost", "127.0.0.1")).strip()
    if host not in {"127.0.0.1", "localhost", "::1"}:
        fail("Security restriction: onebotHost must be a loopback address")
    try:
        port = int(config.get("onebotPort", 3000))
    except (TypeError, ValueError):
        fail("onebotPort must be an integer")
    if not 1024 <= port <= 65535:
        fail("onebotPort must be between 1024 and 65535")

    destination = directory / f"onebot11_{bot_qq}.json"
    source = destination if destination.is_file() else source_skill / "references" / "napcat-onebot11.template.json"
    try:
        napcat = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InstallError(f"NapCat JSON cannot be read: {source}") from exc
    if not isinstance(napcat, dict):
        fail("NapCat JSON root must be an object")
    network = napcat.setdefault("network", {})
    if not isinstance(network, dict):
        fail("NapCat network configuration must be an object")
    servers = network.setdefault("httpServers", [])
    if not isinstance(servers, list):
        fail("NapCat network.httpServers must be an array")
    endpoint = next(
        (item for item in servers if isinstance(item, dict) and item.get("name") == "Codex QQ Assistant"),
        None,
    )
    if endpoint is None:
        endpoint = {}
        servers.append(endpoint)
    endpoint.update({
        "enable": True,
        "name": "Codex QQ Assistant",
        "host": host,
        "port": port,
        "enableCors": False,
        "enableWebsocket": True,
        "messagePostFormat": "array",
        "token": token,
        "debug": False,
    })
    if destination.exists():
        shutil.copy2(destination, backup_path(destination))
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(json.dumps(napcat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(destination)
    return destination, f"http://{host}:{port}"


def install_skill(source: Path) -> Path:
    codex_home = expanded_path(os.environ.get("CODEX_HOME", "~/.codex"))
    skills_root = codex_home / "skills"
    destination = skills_root / "qq-codex-assistant"
    skills_root.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        destination.rename(backup_path(destination))
    shutil.copytree(source, destination)
    return destination


def dependency_python(config_dir: Path, *, skip: bool) -> Path:
    if skip:
        return Path(sys.executable).resolve()
    venv_dir = config_dir / "venv"
    if not venv_dir.exists():
        venv.EnvBuilder(with_pip=True).create(venv_dir)
    python = venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        fail(f"Private Python environment is incomplete; remove and recreate it: {venv_dir}")
    try:
        result = subprocess.run(
            [str(python), "-m", "pip", "install", "--disable-pip-version-check", "websocket-client"],
            text=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        raise InstallError("Private Python environment could not run pip") from exc
    if result.returncode != 0:
        fail("websocket-client installation failed in the private virtual environment")
    return python


def systemd_quote(value: str | Path) -> str:
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def register_linux_service(python: Path, responder: Path, workdir: Path, env_path: Path) -> Path:
    if not shutil.which("systemctl"):
        fail("systemctl was not found; use --skip-service-registration or install a systemd user service manually")
    unit_dir = config_home() / "systemd" / "user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    unit = unit_dir / f"{SERVICE_NAME}.service"
    unit.write_text(
        "[Unit]\n"
        "Description=NapCat OneBot 11 QQ Codex assistant\n"
        "After=network-online.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"WorkingDirectory={systemd_quote(workdir)}\n"
        f"Environment={systemd_quote(f'QQ_ASSISTANT_ENV_FILE={env_path}')}\n"
        f"ExecStart={systemd_quote(python)} {systemd_quote(responder)}\n"
        "Restart=on-failure\n"
        "RestartSec=3\n\n"
        "[Install]\n"
        "WantedBy=default.target\n",
        encoding="utf-8",
    )
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", unit.name], check=True)
    return unit


def register_macos_service(python: Path, responder: Path, workdir: Path, env_path: Path) -> Path:
    agents = Path.home() / "Library" / "LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    plist = agents / f"{LAUNCHD_LABEL}.plist"
    logs = Path.home() / "Library" / "Logs"
    logs.mkdir(parents=True, exist_ok=True)
    with plist.open("wb") as handle:
        plistlib.dump({
            "Label": LAUNCHD_LABEL,
            "ProgramArguments": [str(python), str(responder)],
            "WorkingDirectory": str(workdir),
            "EnvironmentVariables": {"QQ_ASSISTANT_ENV_FILE": str(env_path)},
            "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},
            "StandardOutPath": str(logs / "QQCodexAssistant.log"),
            "StandardErrorPath": str(logs / "QQCodexAssistant.error.log"),
        }, handle)
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", domain, str(plist)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["launchctl", "bootstrap", domain, str(plist)], check=True)
    subprocess.run(["launchctl", "enable", f"{domain}/{LAUNCHD_LABEL}"], check=True)
    return plist


def locate_codex(config: dict[str, Any]) -> str:
    explicit = str(config.get("codexCommand", "")).strip()
    discovered = shutil.which(explicit or "codex")
    if not discovered and explicit and Path(explicit).expanduser().is_file():
        discovered = str(Path(explicit).expanduser().resolve())
    if not discovered:
        fail("Codex CLI was not found; install and sign in to Codex first")
    return str(Path(discovered).resolve())


def run(args: argparse.Namespace) -> dict[str, Any]:
    if sys.platform not in {"darwin", "linux"}:
        fail("This installer supports macOS and Linux; use Install-QQCodexAssistant.ps1 on Windows")
    if sys.version_info < (3, 11):
        fail("Python 3.11 or newer is required")
    config_path = expanded_path(args.config)
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InstallError(f"Configuration cannot be read: {config_path}") from exc
    if not isinstance(config, dict):
        fail("Configuration root must be a JSON object")

    package_root = Path(__file__).resolve().parents[1]
    source_skill = package_root / "skill" / "qq-codex-assistant"
    if not (source_skill / "SKILL.md").is_file():
        fail("The bundled skill is incomplete")
    notification_group = require_numeric_id(config, "notificationGroupId")
    conversation_groups = id_list(config, "conversationGroupIds", required=True)
    task_users = id_list(config, "taskUserIds", required=False)
    assistant_name = require_text(config, "assistantName")
    assistant_persona = require_text(config, "assistantPersona")
    workdir = expanded_path(require_text(config, "codexWorkdir"))
    if not workdir.is_dir():
        fail(f"Codex work directory does not exist: {workdir}")
    roots = [expanded_path(str(item)) for item in config.get("attachmentRoots", [])]
    if not roots:
        roots = [workdir]
    if any(not path.is_dir() for path in roots):
        fail("Every attachmentRoots entry must be an existing directory")
    effort = str(config.get("reasoningEffort", "low")).strip()
    if effort not in {"low", "medium", "high", "xhigh", "max", "ultra"}:
        fail("reasoningEffort is invalid")

    env_path = environment_file()
    existing = read_existing_environment(env_path)
    token = existing.get("QQ_ONEBOT_ACCESS_TOKEN") or secrets.token_urlsafe(32)
    codex = locate_codex(config)
    napcat_file, onebot_url = configure_napcat(config, source_skill, token)
    installed_skill = install_skill(source_skill)
    values = {
        "QQ_NOTIFY_PROVIDER": "onebot11",
        "QQ_ONEBOT_BASE_URL": onebot_url,
        "QQ_ONEBOT_ACCESS_TOKEN": token,
        "QQ_GROUP_ID": notification_group,
        "QQ_CODEX_GROUP_IDS": ",".join(conversation_groups),
        "QQ_CODEX_TASK_USER_IDS": ",".join(task_users),
        "QQ_ASSISTANT_NAME": assistant_name,
        "QQ_ASSISTANT_PERSONA": assistant_persona,
        "QQ_CODEX_MODEL": str(config.get("codexModel", "gpt-5.6-sol")).strip(),
        "QQ_CODEX_REASONING_EFFORT": effort,
        "QQ_CODEX_WORKDIR": str(workdir),
        "QQ_CODEX_COMMAND": codex,
        "QQ_ATTACHMENT_ROOTS": os.pathsep.join(str(path) for path in roots),
        "QQ_NAPCAT_CONFIG_FILE": str(napcat_file),
    }
    write_private_json(env_path, values)

    python = dependency_python(env_path.parent, skip=args.skip_dependency_install)
    service: str = "skipped"
    if not args.skip_service_registration:
        responder = installed_skill / "scripts" / "qq_codex_responder.py"
        if sys.platform == "darwin":
            service = str(register_macos_service(python, responder, installed_skill, env_path))
        else:
            service = str(register_linux_service(python, responder, installed_skill, env_path))
    return {
        "ok": True,
        "platform": "macOS" if sys.platform == "darwin" else "Linux",
        "napcatConfig": str(napcat_file),
        "onebotUrl": onebot_url,
        "conversationGroupCount": len(conversation_groups),
        "taskUserCount": len(task_users),
        "assistantName": assistant_name,
        "installedSkill": str(installed_skill),
        "environmentFile": str(env_path),
        "service": service,
        "token": "<stored securely; not displayed>",
        "next": "Restart NapCat/QQ, then run Verify-QQCodexAssistant.sh",
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="Path to setup.answers.json")
    parser.add_argument("--skip-dependency-install", action="store_true")
    parser.add_argument("--skip-service-registration", action="store_true")
    return parser.parse_args()


def main() -> int:
    try:
        print(json.dumps(run(parse_args()), ensure_ascii=False, indent=2))
        return 0
    except (InstallError, subprocess.CalledProcessError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
