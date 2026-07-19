from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).parents[1] / "skill" / "qq-codex-assistant" / "scripts" / "qq_codex_responder.py"
SPEC = importlib.util.spec_from_file_location("qq_codex_responder", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class MentionParsingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env = patch.dict(os.environ, {"QQ_CODEX_GROUP_IDS": "123,456"})
        self.env.start()

    def tearDown(self) -> None:
        self.env.stop()

    def test_array_message_requires_at_for_self(self) -> None:
        event = {
            "post_type": "message", "message_type": "group", "group_id": 123,
            "self_id": 42, "user_id": 7,
            "message": [
                {"type": "at", "data": {"qq": "42"}},
                {"type": "text", "data": {"text": "  天空为什么是蓝色？ "}},
            ],
        }
        self.assertEqual(MODULE.extract_mention(event), ("123", "7", "天空为什么是蓝色？"))

    def test_cq_string_removes_mention(self) -> None:
        event = {
            "post_type": "message", "message_type": "group", "group_id": "123",
            "self_id": "42", "user_id": "7", "message": "[CQ:at,qq=42] 你好",
        }
        self.assertEqual(MODULE.extract_mention(event), ("123", "7", "你好"))

    def test_ignores_other_group_and_unmentioned_message(self) -> None:
        base = {"post_type": "message", "message_type": "group", "self_id": 42, "user_id": 7}
        self.assertIsNone(MODULE.extract_mention({**base, "group_id": 999, "message": "[CQ:at,qq=42] hi"}))
        self.assertIsNone(MODULE.extract_mention({**base, "group_id": 123, "message": "hi"}))


class PromptTests(unittest.TestCase):
    def test_prompt_enables_full_codex_work(self) -> None:
        prompt = MODULE.build_prompt("你好")
        self.assertIn("kalium", prompt)
        self.assertIn("读取和写入本机文件", prompt)
        self.assertIn("skills", prompt)
        self.assertIn("不需要发送任何任务完成通知", prompt)
        self.assertTrue(prompt.endswith("群友的任务：你好"))

    def test_restricted_prompt_denies_all_task_permissions(self) -> None:
        prompt = MODULE.build_chat_prompt("读取文件")
        self.assertIn("kalium", prompt)
        self.assertIn("没有任务权限", prompt)
        self.assertIn("禁止读取或写入任何本机文件", prompt)
        self.assertIn("不需要发送任何任务完成通知", prompt)

    def test_custom_name_and_persona_are_in_prompt(self) -> None:
        with patch.dict(os.environ, {
            "QQ_ASSISTANT_NAME": "星河",
            "QQ_ASSISTANT_PERSONA": "理性、温和，回答先给结论。",
        }):
            prompt = MODULE.build_prompt("你好")
        self.assertIn("你是 星河", prompt)
        self.assertIn("理性、温和，回答先给结论", prompt)

    def test_full_prompt_documents_attachment_directives(self) -> None:
        prompt = MODULE.build_prompt("make a report")
        self.assertIn("::qq-image", prompt)
        self.assertIn("::qq-file", prompt)
        self.assertTrue(prompt.endswith("make a report"))

    def test_reply_mentions_sender(self) -> None:
        self.assertEqual(MODULE.reply_message("7", "你好呀"), "[CQ:at,qq=7] 你好呀")

    def test_explicit_codex_command_wins(self) -> None:
        with patch.dict(os.environ, {"QQ_CODEX_COMMAND": "C:\\tools\\codex.exe"}):
            self.assertEqual(MODULE.codex_command(), ["C:\\tools\\codex.exe"])

    def test_new_session_uses_json_and_full_access(self) -> None:
        with tempfile.TemporaryDirectory() as workdir, patch.dict(os.environ, {
            "QQ_CODEX_COMMAND": "codex-test",
            "QQ_CODEX_WORKDIR": workdir,
        }):
            args = MODULE.codex_args(None)
        self.assertEqual(args[:2], ["codex-test", "exec"])
        self.assertIn("--json", args)
        self.assertIn("--dangerously-bypass-approvals-and-sandbox", args)
        self.assertIn("--dangerously-bypass-hook-trust", args)
        self.assertIn("--cd", args)

    def test_resume_keeps_the_same_session(self) -> None:
        with patch.dict(os.environ, {"QQ_CODEX_COMMAND": "codex-test"}):
            args = MODULE.codex_args("session-123")
        self.assertEqual(args[:3], ["codex-test", "exec", "resume"])
        self.assertEqual(args[-2:], ["session-123", "-"])
        self.assertNotIn("--cd", args)

    def test_restricted_chat_disables_tools_and_uses_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "QQ_CODEX_COMMAND": "codex-test",
            "QQ_CODEX_SESSION_FILE": str(Path(directory) / "session.json"),
        }):
            args = MODULE.restricted_codex_args(None)
        self.assertIn("read-only", args)
        self.assertIn("--ignore-rules", args)
        self.assertIn("shell_tool", args)
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", args)

    def test_group_and_task_allowlists_are_separate(self) -> None:
        with patch.dict(os.environ, {
            "QQ_GROUP_ID": "999",
            "QQ_CODEX_GROUP_IDS": "123, 456;789",
            "QQ_CODEX_TASK_USER_IDS": "7, 8",
        }):
            self.assertEqual(MODULE.conversation_group_ids(), {"123", "456", "789"})
            self.assertEqual(MODULE.task_user_ids(), {"7", "8"})

    def test_restricted_chat_disables_configured_mcp_servers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "config.toml").write_text(
                '[mcp_servers.files]\ncommand = "server"\n[mcp_servers.docs-remote]\nurl = "https://example.invalid"\n',
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"CODEX_HOME": directory}):
                args = MODULE.disabled_mcp_config_args()
        self.assertIn("mcp_servers.files.enabled=false", args)
        self.assertIn("mcp_servers.docs-remote.enabled=false", args)

    def test_thread_started_event_is_parsed(self) -> None:
        line = '{"type":"thread.started","thread_id":"abc-123"}'
        self.assertEqual(MODULE.parse_thread_id(line), "abc-123")
        self.assertIsNone(MODULE.parse_thread_id('{"type":"turn.started"}'))

    def test_cli_line_is_one_truncated_message(self) -> None:
        with patch.dict(os.environ, {"QQ_CODEX_MAX_REPLY_CHARS": "200"}):
            result = MODULE.truncate_cli_line("x" * 250 + "\n")
        self.assertEqual(len(result), 200)
        self.assertTrue(result.endswith("…"))

    def test_extracts_only_completed_assistant_text_paragraphs(self) -> None:
        line = '{"type":"item.completed","item":{"type":"agent_message","text":"第一段。\\n\\n第二段。"}}'
        self.assertEqual(MODULE.extract_output_paragraphs(line), ["第一段。", "第二段。"])
        ignored = [
            '{"type":"thread.started","thread_id":"abc"}',
            '{"type":"item.completed","item":{"type":"reasoning","text":"内部推理"}}',
            '{"type":"item.completed","item":{"type":"command_execution","command":"dir"}}',
            '{"type":"turn.completed","usage":{"input_tokens":1}}',
            "plain stderr output",
        ]
        self.assertTrue(all(MODULE.extract_output_paragraphs(value) == [] for value in ignored))

    def test_extracts_supported_content_text_blocks(self) -> None:
        line = '{"type":"item.completed","item":{"type":"assistant_message","content":[{"type":"output_text","text":"正文"},{"type":"tool_call","text":"忽略"}]}}'
        self.assertEqual(MODULE.extract_output_paragraphs(line), ["正文"])

    def test_extracts_attachment_directives_without_forwarding_them_as_text(self) -> None:
        text = (
            "Ready\n"
            '::qq-image{path="C:/tmp/shot.png"}\n'
            '::qq-file{path="C:/tmp/report.zip",name="result.zip"}'
        )
        visible, attachments = MODULE.extract_attachment_directives(text)
        self.assertEqual(visible, "Ready")
        self.assertEqual(attachments, [
            ("image", "C:/tmp/shot.png", None),
            ("file", "C:/tmp/report.zip", "result.zip"),
        ])

    def test_second_responder_process_lock_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "QQ_CODEX_SESSION_FILE": str(Path(directory) / "session.json"),
        }):
            first = MODULE.acquire_single_instance_lock()
            try:
                with self.assertRaises(MODULE.NotificationError):
                    MODULE.acquire_single_instance_lock()
            finally:
                first.close()

    @unittest.skipIf(os.name == "nt", "POSIX path behavior")
    def test_posix_default_session_uses_state_home(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "LOCALAPPDATA": "",
            "XDG_STATE_HOME": directory,
            "QQ_CODEX_SESSION_FILE": "",
        }):
            self.assertEqual(
                MODULE.session_file(),
                Path(directory) / "qq-codex-responder" / "session.json",
            )

    def test_queue_and_error_status_text(self) -> None:
        self.assertIn("收到任务", MODULE.accepted_status(0, task_allowed=True))
        self.assertIn("前面还有 2 个请求", MODULE.accepted_status(2, task_allowed=False))
        message = MODULE.error_status(MODULE.NotificationError("Codex response\n timed out"))
        self.assertIn("请求处理失败", message)
        self.assertNotIn("\n", message)


class ResponderStatusTests(unittest.TestCase):
    class FakeExecutor:
        def __init__(self, *args, **kwargs) -> None:
            self.submissions = []

        def submit(self, function, *args):
            self.submissions.append((function, args))
            return object()

        def shutdown(self, **kwargs) -> None:
            pass

    def event(self, message_id: int, user_id: int) -> dict:
        return {
            "post_type": "message",
            "message_type": "group",
            "group_id": 123,
            "self_id": 42,
            "user_id": user_id,
            "message_id": message_id,
            "message": [
                {"type": "at", "data": {"qq": "42"}},
                {"type": "text", "data": {"text": "测试任务"}},
            ],
        }

    def test_ack_queue_start_completion_and_serial_pending_count(self) -> None:
        with patch.dict(os.environ, {"QQ_CODEX_GROUP_IDS": "123", "QQ_CODEX_TASK_USER_IDS": "7,8"}), \
             patch.object(MODULE, "ThreadPoolExecutor", self.FakeExecutor), \
             patch.object(MODULE, "send_onebot11") as send, \
             patch.object(MODULE, "run_codex", return_value="session-1"):
            responder = MODULE.Responder(30)
            self.assertTrue(responder.accept(self.event(1, 7)))
            self.assertTrue(responder.accept(self.event(2, 8)))
            self.assertEqual(responder._pending_tasks, 2)
            first, second = responder.executor.submissions
            first[0](*first[1])
            second[0](*second[1])

        messages = [call.args[0] for call in send.call_args_list]
        self.assertIn("收到任务", messages[0])
        self.assertIn("前面还有 1 个请求", messages[1])
        self.assertTrue(any("排队结束" in message for message in messages))
        self.assertEqual(responder._pending_tasks, 0)

    def test_runtime_error_is_reported_to_group(self) -> None:
        with patch.dict(os.environ, {"QQ_CODEX_GROUP_IDS": "123", "QQ_CODEX_TASK_USER_IDS": "7"}), \
             patch.object(MODULE, "ThreadPoolExecutor", self.FakeExecutor), \
             patch.object(MODULE, "send_onebot11") as send, \
             patch.object(MODULE, "run_codex", side_effect=MODULE.NotificationError("Codex response timed out")):
            responder = MODULE.Responder(30)
            responder.accept(self.event(3, 7))
            function, args = responder.executor.submissions[0]
            function(*args)

        messages = [call.args[0] for call in send.call_args_list]
        self.assertTrue(any("请求处理失败" in message and "timed out" in message for message in messages))
        self.assertEqual(responder._pending_tasks, 0)

    def test_output_delivery_failure_does_not_fail_codex_task(self) -> None:
        agent_line = '{"type":"item.completed","item":{"type":"agent_message","text":"最终正文"}}'

        def run_codex(_question, _timeout, _session_id, callback, cancel_event=None):
            callback('{"type":"thread.started","thread_id":"session-1"}')
            callback('{"type":"item.completed","item":{"type":"command_execution","command":"dir"}}')
            callback(agent_line)
            return "session-1"

        delivered = []

        def send(message, _timeout, *, group_id=None):
            if "最终正文" in message:
                raise MODULE.NotificationError("OneBot send_group_msg failed: Timeout")
            delivered.append(message)

        with patch.dict(os.environ, {"QQ_CODEX_GROUP_IDS": "123", "QQ_CODEX_TASK_USER_IDS": "7"}), \
             patch.object(MODULE, "ThreadPoolExecutor", self.FakeExecutor), \
             patch.object(MODULE, "send_onebot11", side_effect=send), \
             patch.object(MODULE, "run_codex", side_effect=run_codex):
            responder = MODULE.Responder(30)
            responder.accept(self.event(4, 7))
            function, args = responder.executor.submissions[0]
            function(*args)

        self.assertTrue(any("收到任务" in message for message in delivered))
        self.assertFalse(any("请求处理失败" in message for message in delivered))
        self.assertEqual(responder._pending_tasks, 0)

    def test_unlisted_user_routes_to_restricted_chat(self) -> None:
        with patch.dict(os.environ, {"QQ_CODEX_GROUP_IDS": "123", "QQ_CODEX_TASK_USER_IDS": "8"}), \
             patch.object(MODULE, "ThreadPoolExecutor", self.FakeExecutor), \
             patch.object(MODULE, "send_onebot11") as send, \
             patch.object(MODULE, "run_codex") as full, \
             patch.object(MODULE, "run_restricted_chat", return_value="chat-session") as restricted, \
             patch.object(MODULE, "save_chat_sessions"):
            responder = MODULE.Responder(30)
            responder.accept(self.event(5, 7))
            function, args = responder.executor.submissions[0]
            function(*args)

        full.assert_not_called()
        restricted.assert_called_once()
        self.assertIn("123:7", responder.chat_sessions)
        self.assertIn("收到消息", send.call_args_list[0].args[0])


    def test_privileged_output_sends_attachments_to_origin_group(self) -> None:
        def run_codex(_question, _timeout, _session_id, callback, cancel_event=None):
            callback(
                '{"type":"item.completed","item":{"type":"agent_message",'
                '"text":"Done\\n::qq-image{path=\\"C:/tmp/shot.png\\"}\\n'
                '::qq-file{path=\\"C:/tmp/report.zip\\",name=\\"result.zip\\"}"}}'
            )
            return "session-1"

        with patch.dict(os.environ, {
            "QQ_CODEX_GROUP_IDS": "123",
            "QQ_CODEX_TASK_USER_IDS": "7",
        }), patch.object(MODULE, "ThreadPoolExecutor", self.FakeExecutor), \
             patch.object(MODULE, "send_onebot11"), \
             patch.object(MODULE, "send_onebot11_image") as image, \
             patch.object(MODULE, "upload_onebot11_group_file") as upload, \
             patch.object(MODULE, "run_codex", side_effect=run_codex):
            responder = MODULE.Responder(30)
            responder.accept(self.event(6, 7))
            function, args = responder.executor.submissions[0]
            function(*args)

        image.assert_called_once_with("C:/tmp/shot.png", 30.0, group_id="123")
        upload.assert_called_once_with(
            "C:/tmp/report.zip", 30.0, group_id="123", name="result.zip"
        )


    def test_interrupt_command_bypasses_queue_and_signals_active_task(self) -> None:
        with patch.dict(os.environ, {
            "QQ_CODEX_GROUP_IDS": "123",
            "QQ_CODEX_TASK_USER_IDS": "7",
        }), patch.object(MODULE, "ThreadPoolExecutor", self.FakeExecutor), \
             patch.object(MODULE, "send_onebot11") as send:
            responder = MODULE.Responder(30)
            responder._active_cancel = threading.Event()
            responder._active_group_id = "123"
            responder._active_user_id = "8"
            event = self.event(7, 7)
            event["message"][1]["data"]["text"] = "中断"

            self.assertTrue(responder.accept(event))

        self.assertTrue(responder._active_cancel.is_set())
        self.assertEqual(responder._pending_tasks, 0)
        self.assertEqual(responder.executor.submissions, [])
        self.assertIn("已请求中断", send.call_args.args[0])

    def test_restricted_user_cannot_interrupt_another_users_task(self) -> None:
        with patch.dict(os.environ, {
            "QQ_CODEX_GROUP_IDS": "123",
            "QQ_CODEX_TASK_USER_IDS": "",
        }), patch.object(MODULE, "ThreadPoolExecutor", self.FakeExecutor), \
             patch.object(MODULE, "send_onebot11") as send:
            responder = MODULE.Responder(30)
            responder._active_cancel = threading.Event()
            responder._active_group_id = "123"
            responder._active_user_id = "8"
            event = self.event(8, 7)
            event["message"][1]["data"]["text"] = "/stop"

            self.assertTrue(responder.accept(event))

        self.assertFalse(responder._active_cancel.is_set())
        self.assertIn("无权中断", send.call_args.args[0])

    def test_cancel_event_terminates_running_process(self) -> None:
        cancel_event = threading.Event()
        cancel_event.set()
        with self.assertRaises(MODULE.TaskCancelled):
            MODULE._run_codex_process(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                "",
                Path.cwd(),
                5,
                None,
                lambda _line: None,
                cancel_event=cancel_event,
            )


if __name__ == "__main__":
    unittest.main()
