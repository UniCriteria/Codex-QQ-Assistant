#!/usr/bin/env python3
"""Send a Codex task-completion summary to QQ via QQ Bot or OneBot 11."""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any
from pathlib import Path


DEFAULT_QQ_BOT_TOKEN_URL = "https://bots.qq.com/app/getAppAccessToken"
DEFAULT_QQ_BOT_API_BASE = "https://api.sgroup.qq.com"


class NotificationError(RuntimeError):
    """A safe-to-display notification failure."""


def persisted_environment_file() -> Path | None:
    """Return the per-user config file used by macOS/Linux installers."""
    explicit = os.environ.get("QQ_ASSISTANT_ENV_FILE", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    if os.name == "nt":
        return None
    config_home = os.environ.get("XDG_CONFIG_HOME", "").strip()
    root = Path(config_home).expanduser() if config_home else Path.home() / ".config"
    return root / "qq-codex-assistant" / "environment.json"


def load_persisted_environment() -> None:
    """Load missing QQ_* variables without overriding the current process."""
    path = persisted_environment_file()
    if path is None:
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise NotificationError(f"Cannot read persisted QQ assistant environment: {path}") from exc
    if not isinstance(data, dict):
        raise NotificationError(f"Persisted QQ assistant environment must be a JSON object: {path}")
    for name, value in data.items():
        if isinstance(name, str) and name.startswith("QQ_") and isinstance(value, str):
            os.environ.setdefault(name, value)


load_persisted_environment()


def assistant_name() -> str:
    value = " ".join(os.environ.get("QQ_ASSISTANT_NAME", "kalium").split())
    return value[:40] or "kalium"


def env(name: str, *, required: bool = False) -> str:
    value = os.environ.get(name, "").strip()
    if required and not value:
        raise NotificationError(f"Missing required environment variable: {name}")
    return value


def request_json(
    url: str,
    *,
    payload: dict[str, Any],
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
) -> dict[str, Any]:
    # Keep the HTTP body ASCII-only while preserving Unicode through JSON
    # escapes. Some OneBot reverse proxies decode raw UTF-8 with the Windows
    # ANSI code page and replace Chinese characters with question marks.
    encoded = json.dumps(payload, ensure_ascii=True).encode("ascii")
    request_headers = {"Content-Type": "application/json; charset=utf-8"}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, data=encoded, headers=request_headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            status = response.status
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:1000]
        raise NotificationError(f"HTTP {exc.code} from QQ API: {body}") from exc
    except urllib.error.URLError as exc:
        raise NotificationError(f"QQ API network error: {exc.reason}") from exc
    except TimeoutError as exc:
        raise NotificationError("QQ API request timed out") from exc

    if not 200 <= status < 300:
        raise NotificationError(f"Unexpected QQ API HTTP status: {status}")
    if not raw:
        return {}
    try:
        result = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise NotificationError(f"QQ API returned invalid JSON: {raw[:300]}") from exc
    if not isinstance(result, dict):
        raise NotificationError("QQ API returned an unexpected response shape")
    return result


def build_message(title: str, summary: str) -> str:
    max_chars_text = os.environ.get("QQ_NOTIFY_MAX_SUMMARY_CHARS", "1200")
    try:
        max_chars = max(100, min(int(max_chars_text), 5000))
    except ValueError as exc:
        raise NotificationError("QQ_NOTIFY_MAX_SUMMARY_CHARS must be an integer") from exc

    clean_title = " ".join(title.split()) or "Codex 任务"
    clean_summary = " ".join(summary.split())
    if not clean_summary:
        raise NotificationError("Completion summary cannot be empty")
    if len(clean_summary) > max_chars:
        clean_summary = clean_summary[: max_chars - 1] + "…"
    return (
        f"{assistant_name()} 完成通知\n"
        f"任务：{clean_title}\n"
        f"结果：{clean_summary}\n"
        "以上为自动完成通知。"
    )


def provider_name(cli_provider: str | None) -> str:
    provider = (cli_provider or os.environ.get("QQ_NOTIFY_PROVIDER", "")).strip().lower()
    if provider not in {"qqbot", "onebot11"}:
        raise NotificationError("Set QQ_NOTIFY_PROVIDER to qqbot or onebot11")
    return provider


def missing_config(provider: str) -> list[str]:
    required = {
        "qqbot": ["QQ_BOT_APP_ID", "QQ_BOT_CLIENT_SECRET", "QQ_GROUP_OPENID"],
        "onebot11": ["QQ_ONEBOT_BASE_URL", "QQ_ONEBOT_ACCESS_TOKEN", "QQ_GROUP_ID"],
    }[provider]
    return [name for name in required if not os.environ.get(name, "").strip()]


def send_qqbot(message: str, timeout: float) -> dict[str, Any]:
    app_id = env("QQ_BOT_APP_ID", required=True)
    client_secret = env("QQ_BOT_CLIENT_SECRET", required=True)
    group_openid = env("QQ_GROUP_OPENID", required=True)
    token_url = env("QQ_BOT_TOKEN_URL") or DEFAULT_QQ_BOT_TOKEN_URL
    api_base = (env("QQ_BOT_API_BASE") or DEFAULT_QQ_BOT_API_BASE).rstrip("/")

    token_result = request_json(
        token_url,
        payload={"appId": app_id, "clientSecret": client_secret},
        timeout=timeout,
    )
    access_token = str(token_result.get("access_token", "")).strip()
    if not access_token:
        raise NotificationError("QQ token endpoint did not return access_token")

    url = f"{api_base}/v2/groups/{urllib.parse.quote(group_openid, safe='')}/messages"
    return request_json(
        url,
        payload={"content": message, "msg_type": 0},
        headers={
            "Authorization": f"QQBot {access_token}",
            "X-Union-Appid": app_id,
        },
        timeout=timeout,
    )


def send_onebot11(message: str, timeout: float, *, group_id: str | None = None) -> dict[str, Any]:
    base_url = env("QQ_ONEBOT_BASE_URL", required=True).rstrip("/")
    access_token = env("QQ_ONEBOT_ACCESS_TOKEN", required=True)
    target_group_id = str(group_id).strip() if group_id is not None else env("QQ_GROUP_ID", required=True)
    if not target_group_id:
        raise NotificationError("Missing OneBot target group ID")
    result = request_json(
        f"{base_url}/send_group_msg",
        payload={"group_id": target_group_id, "message": message},
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=timeout,
    )
    if result.get("status") != "ok" or result.get("retcode", 0) != 0:
        safe = {key: result.get(key) for key in ("status", "retcode", "message", "wording")}
        raise NotificationError(f"OneBot send_group_msg failed: {json.dumps(safe, ensure_ascii=False)}")
    return result


def attachment_max_bytes() -> int:
    raw = os.environ.get("QQ_ATTACHMENT_MAX_BYTES", str(50 * 1024 * 1024)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise NotificationError("QQ_ATTACHMENT_MAX_BYTES must be an integer") from exc
    if value < 1:
        raise NotificationError("QQ_ATTACHMENT_MAX_BYTES must be positive")
    return value


def attachment_roots() -> list[Path]:
    raw = os.environ.get("QQ_ATTACHMENT_ROOTS", "").strip()
    if not raw:
        return []
    roots: list[Path] = []
    for item in raw.split(os.pathsep):
        if item.strip():
            roots.append(Path(item.strip()).expanduser().resolve(strict=True))
    return roots


def validate_attachment(path: str | os.PathLike[str]) -> Path:
    try:
        resolved = Path(path).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise NotificationError(f"Attachment does not exist or cannot be resolved: {path}") from exc
    if not resolved.is_file():
        raise NotificationError(f"Attachment is not a regular file: {resolved}")
    try:
        size = resolved.stat().st_size
    except OSError as exc:
        raise NotificationError(f"Attachment cannot be read: {resolved.name}") from exc
    if size > attachment_max_bytes():
        raise NotificationError(
            f"Attachment exceeds QQ_ATTACHMENT_MAX_BYTES ({size} bytes): {resolved.name}"
        )
    roots = attachment_roots()
    if roots and not any(resolved == root or root in resolved.parents for root in roots):
        raise NotificationError(f"Attachment is outside QQ_ATTACHMENT_ROOTS: {resolved}")
    return resolved


def onebot_target_group(group_id: str | None) -> str:
    target = str(group_id).strip() if group_id is not None else env("QQ_GROUP_ID", required=True)
    if not target:
        raise NotificationError("Missing OneBot target group ID")
    return target


def check_onebot_result(result: dict[str, Any], action: str) -> dict[str, Any]:
    if result.get("status") != "ok" or result.get("retcode", 0) != 0:
        safe = {key: result.get(key) for key in ("status", "retcode", "message", "wording")}
        raise NotificationError(f"OneBot {action} failed: {json.dumps(safe, ensure_ascii=False)}")
    return result


def send_onebot11_image(
    path: str | os.PathLike[str], timeout: float, *, group_id: str | None = None
) -> dict[str, Any]:
    resolved = validate_attachment(path)
    base_url = env("QQ_ONEBOT_BASE_URL", required=True).rstrip("/")
    access_token = env("QQ_ONEBOT_ACCESS_TOKEN", required=True)
    try:
        encoded = base64.b64encode(resolved.read_bytes()).decode("ascii")
    except OSError as exc:
        raise NotificationError(f"Attachment cannot be read: {resolved.name}") from exc
    result = request_json(
        f"{base_url}/send_group_msg",
        payload={
            "group_id": onebot_target_group(group_id),
            "message": [{"type": "image", "data": {"file": f"base64://{encoded}"}}],
        },
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=timeout,
    )
    return check_onebot_result(result, "send_group_msg")


def upload_onebot11_group_file(
    path: str | os.PathLike[str],
    timeout: float,
    *,
    group_id: str | None = None,
    name: str | None = None,
) -> dict[str, Any]:
    resolved = validate_attachment(path)
    upload_name = Path(name).name if name else resolved.name
    if not upload_name or upload_name in {".", ".."}:
        raise NotificationError("Attachment name must be a file name")
    base_url = env("QQ_ONEBOT_BASE_URL", required=True).rstrip("/")
    access_token = env("QQ_ONEBOT_ACCESS_TOKEN", required=True)
    result = request_json(
        f"{base_url}/upload_group_file",
        payload={
            "group_id": onebot_target_group(group_id),
            "file": str(resolved),
            "name": upload_name,
        },
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=timeout,
    )
    return check_onebot_result(result, "upload_group_file")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--title", default="Codex 任务", help="Short task title")
    parser.add_argument("--summary", help="Final completion summary")
    parser.add_argument("--image", action="append", default=[], help="Local image path; repeatable (OneBot 11)")
    parser.add_argument("--file", action="append", default=[], help="Local file path; repeatable (OneBot 11)")
    parser.add_argument("--provider", choices=("qqbot", "onebot11"), help="Override provider")
    parser.add_argument("--timeout", type=float, default=20.0, help="HTTP timeout in seconds")
    parser.add_argument("--dry-run", action="store_true", help="Print the message without sending")
    parser.add_argument("--check-config", action="store_true", help="Validate required variable names")
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    args = parse_args()
    try:
        provider = provider_name(args.provider)
        missing = missing_config(provider)
        if args.check_config:
            result = {"ok": not missing, "provider": provider, "missing": missing}
            print(json.dumps(result, ensure_ascii=False))
            return 0 if not missing else 2
        if args.summary is None:
            raise NotificationError("--summary is required unless --check-config is used")

        message = build_message(args.title, args.summary)
        images = [str(validate_attachment(path)) for path in args.image]
        files = [str(validate_attachment(path)) for path in args.file]
        if (images or files) and provider != "onebot11":
            raise NotificationError("Local --image and --file attachments currently require provider onebot11")
        if args.dry_run:
            print(json.dumps({
                "ok": True,
                "dry_run": True,
                "provider": provider,
                "message": message,
                "images": images,
                "files": files,
            }, ensure_ascii=False))
            return 0
        if missing:
            raise NotificationError("Missing required environment variable(s): " + ", ".join(missing))

        response = send_qqbot(message, args.timeout) if provider == "qqbot" else send_onebot11(message, args.timeout)
        for path in images:
            send_onebot11_image(path, args.timeout)
        for path in files:
            upload_onebot11_group_file(path, args.timeout)
        message_id = response.get("id") or response.get("message_id")
        if message_id is None and isinstance(response.get("data"), dict):
            message_id = response["data"].get("message_id")
        print(json.dumps({"ok": True, "provider": provider, "message_id": message_id}, ensure_ascii=False))
        return 0
    except NotificationError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
