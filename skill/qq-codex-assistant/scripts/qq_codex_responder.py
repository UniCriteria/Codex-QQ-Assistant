#!/usr/bin/env python3
"""Run kalium, a permission-aware Codex assistant for OneBot 11 groups."""

from __future__ import annotations

import argparse
import json
import os
import queue
import re
import signal
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import urllib.parse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

try:
    import websocket
except ImportError:  # pragma: no cover - exercised by startup on minimal installs
    websocket = None

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from send_qq_notification import (  # noqa: E402
    NotificationError,
    env,
    send_onebot11,
    send_onebot11_image,
    upload_onebot11_group_file,
)


DEFAULT_MODEL = "gpt-5.6-sol"
DEFAULT_REASONING_EFFORT = "low"
DEFAULT_MAX_REPLY_CHARS = 1800
CQ_AT_RE = re.compile(r"\[CQ:at,qq=([^,\]]+)(?:,[^\]]*)?\]")
ID_SEPARATOR_RE = re.compile(r"[\s,;]+")
ATTACHMENT_DIRECTIVE_RE = re.compile(
    r'^::qq-(image|file)\{path="([^"\r\n]+)"(?:,name="([^"\r\n]+)")?\}\s*$'
)
ATTACHMENT_PROMPT = (
    "\n\n如果任务生成了用户需要接收的本地文件，可在最终回答中另起一行输出附件指令：\n"
    '图片：::qq-image{path="C:/绝对路径/image.png"}\n'
    '普通文件：::qq-file{path="C:/绝对路径/report.zip",name="可选文件名.zip"}\n'
    "路径必须是当前操作系统上已存在的绝对文件路径。"
    "只为应交付给当前请求者的文件输出指令；不要发送凭据、密钥、Cookie 或其他敏感文件。"
    "附件指令不会作为文字转发，而会由 responder 上传到当前任务所在群。"
)
INTERRUPT_COMMANDS = {"中断", "停止", "/stop", "/cancel"}


class TaskCancelled(NotificationError):
    """The active Codex process was intentionally interrupted from QQ."""
RESTRICTED_FEATURES = (
    "shell_tool",
    "apps",
    "browser_use",
    "browser_use_external",
    "browser_use_full_cdp_access",
    "computer_use",
    "image_generation",
    "multi_agent",
    "plugins",
    "hooks",
)


def assistant_name() -> str:
    value = " ".join(env("QQ_ASSISTANT_NAME").split())
    return value[:40] or "kalium"


def assistant_persona() -> str:
    value = " ".join(env("QQ_ASSISTANT_PERSONA").split())
    return value[:2000] or "语气稳重、简洁、礼貌、专业，不过度卖萌。"


def codex_command() -> list[str]:
    explicit = env("QQ_CODEX_COMMAND")
    if explicit:
        return [explicit]
    appdata = os.environ.get("APPDATA", "").strip()
    npm_binary = (
        Path(appdata)
        / "npm"
        / "node_modules"
        / "@openai"
        / "codex"
        / "node_modules"
        / "@openai"
        / "codex-win32-x64"
        / "vendor"
        / "x86_64-pc-windows-msvc"
        / "bin"
        / "codex.exe"
    )
    if appdata and npm_binary.is_file():
        return [str(npm_binary)]
    npm_entry = Path(appdata) / "npm" / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
    node = shutil.which("node")
    if appdata and node and npm_entry.is_file():
        return [node, str(npm_entry)]
    discovered = shutil.which("codex")
    return [discovered] if discovered else []


def onebot_ws_url() -> str:
    explicit = env("QQ_ONEBOT_WS_URL")
    if explicit:
        return explicit
    parsed = urllib.parse.urlsplit(env("QQ_ONEBOT_BASE_URL", required=True))
    scheme = {"http": "ws", "https": "wss"}.get(parsed.scheme.lower())
    if not scheme or not parsed.netloc:
        raise NotificationError("QQ_ONEBOT_BASE_URL must be an HTTP(S) URL")
    return urllib.parse.urlunsplit((scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))


def missing_responder_config() -> list[str]:
    names = ["QQ_ONEBOT_BASE_URL", "QQ_ONEBOT_ACCESS_TOKEN"]
    missing = [name for name in names if not os.environ.get(name, "").strip()]
    if not conversation_group_ids(required=False):
        missing.append("QQ_CODEX_GROUP_IDS (or QQ_GROUP_ID)")
    return missing


def parse_id_list(value: str) -> set[str]:
    return {part for part in ID_SEPARATOR_RE.split(value.strip()) if part}


def conversation_group_ids(*, required: bool = True) -> set[str]:
    configured = parse_id_list(env("QQ_CODEX_GROUP_IDS"))
    if configured:
        return configured
    fallback = env("QQ_GROUP_ID")
    if fallback:
        return {fallback}
    if required:
        raise NotificationError("Set QQ_CODEX_GROUP_IDS for conversation groups")
    return set()


def task_user_ids() -> set[str]:
    return parse_id_list(env("QQ_CODEX_TASK_USER_IDS"))


def disabled_mcp_config_args() -> list[str]:
    codex_home = Path(os.environ.get("CODEX_HOME", "").strip() or Path.home() / ".codex")
    try:
        config = tomllib.loads((codex_home / "config.toml").read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return []
    servers = config.get("mcp_servers") if isinstance(config, dict) else None
    if not isinstance(servers, dict):
        return []
    args: list[str] = []
    for name in servers:
        server_name = str(name)
        if not re.fullmatch(r"[A-Za-z0-9_-]+", server_name):
            raise NotificationError(f"Unsupported MCP server name in restricted mode: {server_name}")
        args.extend(["-c", f"mcp_servers.{server_name}.enabled=false"])
    return args


def extract_mention(event: dict[str, Any]) -> tuple[str, str, str] | None:
    """Return (group_id, sender_id, question) for an allowed group mention."""
    if event.get("post_type") != "message" or event.get("message_type") != "group":
        return None
    group_id = str(event.get("group_id", ""))
    if group_id not in conversation_group_ids():
        return None

    self_id = str(event.get("self_id", ""))
    sender_id = str(event.get("user_id", ""))
    if not self_id or not sender_id or sender_id == self_id:
        return None

    message = event.get("message", event.get("raw_message", ""))
    mentioned = False
    parts: list[str] = []
    if isinstance(message, list):
        for segment in message:
            if not isinstance(segment, dict):
                continue
            kind = segment.get("type")
            data = segment.get("data") if isinstance(segment.get("data"), dict) else {}
            if kind == "at" and str(data.get("qq", "")) == self_id:
                mentioned = True
            elif kind == "text":
                parts.append(str(data.get("text", "")))
    else:
        raw = str(message)
        mentioned = any(match.group(1) == self_id for match in CQ_AT_RE.finditer(raw))
        parts.append(CQ_AT_RE.sub(" ", raw))

    if not mentioned:
        return None
    question = " ".join(" ".join(parts).split())
    return group_id, sender_id, question


def _base_build_prompt(question: str) -> str:
    return (
        f"你是 {assistant_name()}，一名常驻在 QQ 群中的小助手。你的性格与表达规范是：{assistant_persona()}"
        "当前发言者位于任务权限白名单中。请像本机 Codex CLI 一样完成其请求："
        "可以读取和写入本机文件、运行命令、修改代码并使用已安装的 skills 与工具。"
        "保持准确，不要虚构执行结果。每次只处理当前请求，完成后给出清楚的最终答复。"
        "本次群聊明确不需要发送任何任务完成通知；不要调用 QQ 完成通知脚本或发送额外完成通知。\n\n"
        f"群友的任务：{question}"
    )


def build_prompt(question: str) -> str:
    base = _base_build_prompt(question)
    if "\n\n" not in base:
        return base + ATTACHMENT_PROMPT
    prefix, task_line = base.rsplit("\n\n", 1)
    return prefix + ATTACHMENT_PROMPT + "\n\n" + task_line


def build_chat_prompt(question: str) -> str:
    return (
        f"你是 {assistant_name()}，一名常驻在 QQ 群中的小助手。你的性格与表达规范是：{assistant_persona()}"
        "当前发言者没有任务权限，只允许普通文字对话。禁止读取或写入任何本机文件，禁止运行命令，"
        "禁止使用 skills、插件、MCP、浏览器、电脑控制、外部网络或其他工具，也不要提供虚假的执行结果。"
        "如果对方要求执行任务、操作设备或访问本机数据，请明确说明其账号没有任务权限；仍可提供一般知识与文字建议。"
        "本次群聊不需要发送任何任务完成通知。\n\n"
        f"群友的话：{question}"
    )


def codex_workdir() -> Path:
    configured = env("QQ_CODEX_WORKDIR")
    path = Path(configured).expanduser() if configured else Path.home()
    if not path.is_dir():
        raise NotificationError("QQ_CODEX_WORKDIR must be an existing directory")
    return path.resolve()


def session_file() -> Path:
    configured = env("QQ_CODEX_SESSION_FILE")
    if configured:
        return Path(configured).expanduser()
    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    state_home = os.environ.get("XDG_STATE_HOME", "").strip()
    if local_appdata:
        root = Path(local_appdata)
    elif state_home:
        root = Path(state_home).expanduser()
    elif os.name == "nt":
        root = Path.home() / ".codex"
    else:
        root = Path.home() / ".local" / "state"
    return root / "qq-codex-responder" / "session.json"


def load_session_id() -> str | None:
    try:
        data = json.loads(session_file().read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return None
    value = data.get("session_id") if isinstance(data, dict) else None
    return str(value).strip() or None if value is not None else None


def save_session_id(value: str) -> None:
    path = session_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps({"session_id": value}), encoding="utf-8")
    temporary.replace(path)


def chat_sessions_file() -> Path:
    return session_file().with_name("chat-sessions.json")


def restricted_workdir() -> Path:
    path = session_file().with_name("restricted-chat-workdir")
    path.mkdir(parents=True, exist_ok=True)
    return path.resolve()


def load_chat_sessions() -> dict[str, str]:
    try:
        data = json.loads(chat_sessions_file().read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(key): str(value)
        for key, value in data.items()
        if str(key).strip() and str(value).strip()
    }


def save_chat_sessions(values: dict[str, str]) -> None:
    path = chat_sessions_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(values, ensure_ascii=True, sort_keys=True), encoding="utf-8")
    temporary.replace(path)


def acquire_single_instance_lock() -> Any:
    """Hold a non-blocking process lock beside the persisted session state."""
    path = session_file().with_name("responder.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    handle.seek(0, os.SEEK_END)
    if handle.tell() == 0:
        handle.write(b"\0")
        handle.flush()
    handle.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        raise NotificationError("Another QQ Codex responder instance is already running") from exc
    return handle


def max_reply_chars() -> int:
    try:
        value = int(env("QQ_CODEX_MAX_REPLY_CHARS") or str(DEFAULT_MAX_REPLY_CHARS))
    except ValueError as exc:
        raise NotificationError("QQ_CODEX_MAX_REPLY_CHARS must be an integer") from exc
    return max(200, min(value, 5000))


def truncate_cli_line(line: str) -> str:
    compact = line.rstrip("\r\n")
    limit = max_reply_chars()
    return compact if len(compact) <= limit else compact[: limit - 1] + "…"


def split_output_paragraphs(text: str) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"(?:\r?\n\s*){2,}", text) if part.strip()]
    limit = max_reply_chars()
    return [paragraph[start:start + limit] for paragraph in paragraphs for start in range(0, len(paragraph), limit)]


def extract_output_paragraphs(line: str) -> list[str]:
    """Extract completed assistant text only; ignore CLI metadata and tool events."""
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return []
    if not isinstance(event, dict) or event.get("type") != "item.completed":
        return []
    item = event.get("item")
    if not isinstance(item, dict) or item.get("type") not in {"agent_message", "assistant_message"}:
        return []

    texts: list[str] = []
    direct_text = item.get("text")
    if isinstance(direct_text, str):
        texts.append(direct_text)
    content = item.get("content")
    if isinstance(content, list):
        for block in content:
            if not isinstance(block, dict) or block.get("type") not in {"text", "output_text"}:
                continue
            block_text = block.get("text")
            if isinstance(block_text, str):
                texts.append(block_text)
    return [paragraph for text in texts for paragraph in split_output_paragraphs(text)]


def extract_attachment_directives(
    text: str,
) -> tuple[str, list[tuple[str, str, str | None]]]:
    visible_lines: list[str] = []
    attachments: list[tuple[str, str, str | None]] = []
    for line in text.splitlines():
        match = ATTACHMENT_DIRECTIVE_RE.fullmatch(line.strip())
        if match:
            attachments.append((match.group(1), match.group(2), match.group(3)))
        else:
            visible_lines.append(line)
    return "\n".join(visible_lines).strip(), attachments


def parse_thread_id(line: str) -> str | None:
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(event, dict) or event.get("type") != "thread.started":
        return None
    value = event.get("thread_id")
    return str(value).strip() or None if value is not None else None


def codex_args(session_id: str | None) -> list[str]:
    command = codex_command()
    if not command:
        raise NotificationError("Codex CLI was not found; set QQ_CODEX_COMMAND")
    model = env("QQ_CODEX_MODEL") or DEFAULT_MODEL
    effort = env("QQ_CODEX_REASONING_EFFORT") or DEFAULT_REASONING_EFFORT
    common = [
        "--json",
        "--model",
        model,
        "-c",
        f'model_reasoning_effort="{effort}"',
        "--dangerously-bypass-approvals-and-sandbox",
        "--dangerously-bypass-hook-trust",
        "--skip-git-repo-check",
    ]
    if session_id:
        return command + ["exec", "resume", *common, session_id, "-"]
    return command + [
        "exec",
        *common,
        "--cd",
        str(codex_workdir()),
        "-",
    ]


def restricted_codex_args(session_id: str | None) -> list[str]:
    command = codex_command()
    if not command:
        raise NotificationError("Codex CLI was not found; set QQ_CODEX_COMMAND")
    model = env("QQ_CODEX_MODEL") or DEFAULT_MODEL
    effort = env("QQ_CODEX_REASONING_EFFORT") or DEFAULT_REASONING_EFFORT
    common = [
        "--json",
        "--model",
        model,
        "-c",
        f'model_reasoning_effort="{effort}"',
        "-c",
        'web_search="disabled"',
        "--ignore-rules",
        "--skip-git-repo-check",
    ]
    common.extend(disabled_mcp_config_args())
    for feature in RESTRICTED_FEATURES:
        common.extend(["--disable", feature])
    if session_id:
        return command + ["exec", "resume", *common, session_id, "-"]
    return command + [
        "exec",
        *common,
        "--sandbox",
        "read-only",
        "--cd",
        str(restricted_workdir()),
        "-",
    ]


def _run_codex_process(
    args: list[str],
    prompt: str,
    workdir: Path,
    timeout: float,
    session_id: str | None,
    on_line: Callable[[str], None],
    on_thread_started: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> str | None:
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        process = subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=workdir,
            bufsize=1,
            creationflags=creationflags,
            start_new_session=os.name != "nt",
        )
    except FileNotFoundError as exc:
        raise NotificationError("Codex CLI was not found; set QQ_CODEX_COMMAND") from exc
    except PermissionError as exc:
        raise NotificationError("Codex CLI could not be started due to OS permissions") from exc

    assert process.stdin is not None and process.stdout is not None
    output: queue.Queue[str | None] = queue.Queue()

    def read_output() -> None:
        try:
            for raw_line in process.stdout:
                output.put(raw_line)
        finally:
            output.put(None)

    reader = threading.Thread(target=read_output, name="qq-codex-output", daemon=True)
    reader.start()
    process.stdin.write(prompt)
    process.stdin.close()

    deadline = time.monotonic() + timeout
    discovered_session_id = session_id
    recent_lines: deque[str] = deque(maxlen=3)
    try:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise TaskCancelled("Task interrupted by QQ command")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise NotificationError("Codex response timed out")
            try:
                line = output.get(timeout=min(0.25, remaining))
            except queue.Empty:
                continue
            if line is None:
                break
            clean = line.rstrip("\r\n")
            if not clean:
                continue
            recent_lines.append(clean)
            new_session_id = parse_thread_id(clean)
            if new_session_id:
                discovered_session_id = new_session_id
                if on_thread_started is not None:
                    on_thread_started(new_session_id)
            on_line(clean)
        return_code = process.wait(timeout=max(0.1, deadline - time.monotonic()))
    except Exception:
        terminate_process_tree(process)
        reader.join(timeout=5)
        process.stdout.close()
        raise

    if return_code != 0:
        detail = " ".join(recent_lines)[:500]
        print(json.dumps({
            "ok": False,
            "event": "codex_process_failed",
            "exit_code": return_code,
            "detail": detail,
        }, ensure_ascii=False), file=sys.stderr, flush=True)
        raise NotificationError(f"Codex CLI failed with exit code {return_code}")
    return discovered_session_id


def run_codex(
    question: str,
    timeout: float,
    session_id: str | None,
    on_line: Callable[[str], None],
    cancel_event: threading.Event | None = None,
) -> str | None:
    return _run_codex_process(
        codex_args(session_id),
        build_prompt(question),
        codex_workdir(),
        timeout,
        session_id,
        on_line,
        save_session_id,
        cancel_event,
    )


def run_restricted_chat(
    question: str,
    timeout: float,
    session_id: str | None,
    on_line: Callable[[str], None],
    cancel_event: threading.Event | None = None,
) -> str | None:
    return _run_codex_process(
        restricted_codex_args(session_id),
        build_chat_prompt(question),
        restricted_workdir(),
        timeout,
        session_id,
        on_line,
        cancel_event=cancel_event,
    )


def terminate_process_tree(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            process.kill()
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait(timeout=5)


def is_interrupt_command(question: str) -> bool:
    return question.strip().lower() in INTERRUPT_COMMANDS


def reply_message(sender_id: str, answer: str) -> str:
    return f"[CQ:at,qq={sender_id}] {answer}"


def accepted_status(queue_ahead: int, *, task_allowed: bool) -> str:
    subject = "任务" if task_allowed else "消息"
    if queue_ahead <= 0:
        return f"{assistant_name()} 已收到{subject}，正在处理。"
    return f"{assistant_name()} 已收到{subject}，当前已排队；前面还有 {queue_ahead} 个请求。"


def error_status(exc: Exception) -> str:
    detail = " ".join(str(exc).split()) or exc.__class__.__name__
    limit = min(max_reply_chars() - 40, 500)
    if len(detail) > limit:
        detail = detail[: limit - 1] + "…"
    return f"请求处理失败：{detail}。请稍后重试，或提供更明确的描述。"


class Responder:
    def __init__(self, timeout: float) -> None:
        self.timeout = timeout
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="qq-codex")
        self.session_id = load_session_id()
        self.chat_sessions = load_chat_sessions()
        self._seen: deque[str] = deque(maxlen=1000)
        self._seen_set: set[str] = set()
        self._pending_tasks = 0
        self._lock = threading.Lock()
        self._active_cancel: threading.Event | None = None
        self._active_group_id: str | None = None
        self._active_user_id: str | None = None

    def close(self) -> None:
        with self._lock:
            if self._active_cancel is not None:
                self._active_cancel.set()
        self.executor.shutdown(wait=False, cancel_futures=True)

    def _send_message(self, group_id: str, sender_id: str, message: str, failure_event: str) -> bool:
        try:
            send_onebot11(
                reply_message(sender_id, truncate_cli_line(message)),
                min(self.timeout, 10.0),
                group_id=group_id,
            )
            return True
        except Exception as exc:
            print(json.dumps({
                "ok": False,
                "event": failure_event,
                "group_id": group_id,
                "user_id": sender_id,
                "error": " ".join(str(exc).split())[:300],
            }, ensure_ascii=False), file=sys.stderr, flush=True)
            return False

    def _send_status(self, group_id: str, sender_id: str, message: str) -> bool:
        return self._send_message(group_id, sender_id, message, "status_send_failed")

    def _send_output(self, group_id: str, sender_id: str, message: str) -> bool:
        return self._send_message(group_id, sender_id, message, "output_send_failed")

    def _send_attachment(
        self,
        group_id: str,
        sender_id: str,
        kind: str,
        path: str,
        name: str | None,
    ) -> bool:
        try:
            if kind == "image":
                send_onebot11_image(path, min(self.timeout, 30.0), group_id=group_id)
            else:
                upload_onebot11_group_file(
                    path,
                    min(self.timeout, 30.0),
                    group_id=group_id,
                    name=name,
                )
            return True
        except Exception as exc:
            safe_error = " ".join(str(exc).split())[:300]
            print(json.dumps({
                "ok": False,
                "event": "attachment_send_failed",
                "group_id": group_id,
                "user_id": sender_id,
                "kind": kind,
                "error": safe_error,
            }, ensure_ascii=False), file=sys.stderr, flush=True)
            self._send_status(group_id, sender_id, f"附件发送失败：{safe_error}")
            return False

    def _request_interrupt(self, group_id: str, sender_id: str, task_allowed: bool) -> bool:
        with self._lock:
            cancel_event = self._active_cancel
            same_group = self._active_group_id == group_id
            authorized = task_allowed or self._active_user_id == sender_id
            if cancel_event is not None and same_group and authorized:
                cancel_event.set()
                message = "已请求中断当前任务。"
            elif cancel_event is None or not same_group:
                message = "当前群没有正在运行的任务。"
            else:
                message = "你无权中断其他用户的任务。"
        self._send_status(group_id, sender_id, message)
        return True

    def accept(self, event: dict[str, Any]) -> bool:
        parsed = extract_mention(event)
        if parsed is None:
            return False
        group_id, sender_id, question = parsed
        task_allowed = sender_id in task_user_ids()
        message_id = str(event.get("message_id", ""))
        with self._lock:
            if message_id:
                if message_id in self._seen_set:
                    return False
                if len(self._seen) == self._seen.maxlen:
                    self._seen_set.discard(self._seen[0])
                self._seen.append(message_id)
                self._seen_set.add(message_id)
        if is_interrupt_command(question):
            return self._request_interrupt(group_id, sender_id, task_allowed)
        with self._lock:
            queue_ahead = self._pending_tasks
            self._pending_tasks += 1
        self._send_status(group_id, sender_id, accepted_status(queue_ahead, task_allowed=task_allowed))
        try:
            self.executor.submit(self._answer, group_id, sender_id, question, queue_ahead > 0, task_allowed)
        except Exception as exc:
            with self._lock:
                self._pending_tasks -= 1
            self._send_status(group_id, sender_id, error_status(exc))
            return False
        return True

    def _answer(
        self,
        group_id: str,
        sender_id: str,
        question: str,
        was_queued: bool,
        task_allowed: bool,
    ) -> None:
        cancel_event = threading.Event()
        with self._lock:
            self._active_cancel = cancel_event
            self._active_group_id = group_id
            self._active_user_id = sender_id
        try:
            if was_queued:
                self._send_status(group_id, sender_id, "排队结束，正在处理你的请求。")
            if not question:
                self._send_status(group_id, sender_id, f"{assistant_name()} 已收到呼叫，请补充具体内容。")
            else:
                def forward(line: str) -> None:
                    for paragraph in extract_output_paragraphs(line):
                        if not task_allowed:
                            self._send_output(group_id, sender_id, paragraph)
                            continue
                        visible, attachments = extract_attachment_directives(paragraph)
                        if visible:
                            self._send_output(group_id, sender_id, visible)
                        for kind, path, name in attachments:
                            self._send_attachment(group_id, sender_id, kind, path, name)

                if task_allowed:
                    self.session_id = run_codex(
                        question,
                        self.timeout,
                        self.session_id,
                        forward,
                        cancel_event=cancel_event,
                    )
                else:
                    chat_key = f"{group_id}:{sender_id}"
                    chat_session = run_restricted_chat(
                        question,
                        self.timeout,
                        self.chat_sessions.get(chat_key),
                        forward,
                        cancel_event=cancel_event,
                    )
                    if chat_session:
                        self.chat_sessions[chat_key] = chat_session
                        save_chat_sessions(self.chat_sessions)
            print(json.dumps({
                "ok": True,
                "event": "replied",
                "group_id": group_id,
                "user_id": sender_id,
                "task_allowed": task_allowed,
            }, ensure_ascii=False), flush=True)
        except TaskCancelled:
            print(json.dumps({
                "ok": True,
                "event": "task_interrupted",
                "group_id": group_id,
                "user_id": sender_id,
            }, ensure_ascii=False), flush=True)
            self._send_status(group_id, sender_id, "当前任务已中断。")
        except Exception as exc:
            safe_error = str(exc)
            print(json.dumps({"ok": False, "event": "reply_failed", "error": safe_error}, ensure_ascii=False), file=sys.stderr, flush=True)
            self._send_status(group_id, sender_id, error_status(exc))
        finally:
            with self._lock:
                if self._active_cancel is cancel_event:
                    self._active_cancel = None
                    self._active_group_id = None
                    self._active_user_id = None
                self._pending_tasks -= 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-config", action="store_true", help="Check required variable names and dependencies")
    parser.add_argument("--timeout", type=float, default=3600.0, help="Maximum duration of one queued Codex task")
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    args = parse_args()
    missing = missing_responder_config()
    dependency_missing = websocket is None
    command_missing = not codex_command()
    if args.check_config:
        print(json.dumps({
            "ok": not missing and not dependency_missing and not command_missing,
            "missing": missing,
            "websocket_client_available": not dependency_missing,
            "codex_command_available": not command_missing,
            "model": env("QQ_CODEX_MODEL") or DEFAULT_MODEL,
            "reasoning_effort": env("QQ_CODEX_REASONING_EFFORT") or DEFAULT_REASONING_EFFORT,
            "workdir": str(codex_workdir()) if not missing else None,
            "full_access": True,
            "conversation_group_count": len(conversation_group_ids(required=False)),
            "task_user_count": len(task_user_ids()),
            "unlisted_users_mode": "restricted_conversation",
            "conversation_completion_notifications": False,
            "max_parallel_tasks": 1,
            "session_persistence": str(session_file()),
        }, ensure_ascii=False))
        return 0 if not missing and not dependency_missing and not command_missing else 2
    if missing:
        print(json.dumps({"ok": False, "error": "Missing required environment variable(s): " + ", ".join(missing)}, ensure_ascii=False), file=sys.stderr)
        return 2
    if dependency_missing:
        print(json.dumps({"ok": False, "error": "Install websocket-client"}, ensure_ascii=False), file=sys.stderr)
        return 2
    if command_missing:
        print(json.dumps({"ok": False, "error": "Codex CLI was not found; set QQ_CODEX_COMMAND"}, ensure_ascii=False), file=sys.stderr)
        return 2

    try:
        instance_lock = acquire_single_instance_lock()
    except NotificationError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 3
    responder = Responder(args.timeout)
    token = env("QQ_ONEBOT_ACCESS_TOKEN", required=True)
    headers = [f"Authorization: Bearer {token}"] if token else []

    def on_message(_ws: Any, raw: str) -> None:
        try:
            event = json.loads(raw)
            if isinstance(event, dict):
                responder.accept(event)
        except json.JSONDecodeError:
            print(json.dumps({"ok": False, "event": "invalid_event_json"}), file=sys.stderr, flush=True)

    try:
        delay = 1.0
        while True:
            app = websocket.WebSocketApp(onebot_ws_url(), header=headers, on_message=on_message)
            print(json.dumps({"ok": True, "event": "connecting", "model": env("QQ_CODEX_MODEL") or DEFAULT_MODEL, "reasoning_effort": env("QQ_CODEX_REASONING_EFFORT") or DEFAULT_REASONING_EFFORT}, ensure_ascii=False), flush=True)
            app.run_forever(ping_interval=30, ping_timeout=10)
            time.sleep(delay)
            delay = min(delay * 2, 30.0)
    except KeyboardInterrupt:
        return 0
    finally:
        responder.close()
        instance_lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
