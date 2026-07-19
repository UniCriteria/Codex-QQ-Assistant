from __future__ import annotations

import importlib.util
import base64
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).parents[1] / "skill" / "qq-codex-assistant" / "scripts" / "send_qq_notification.py"
SPEC = importlib.util.spec_from_file_location("send_qq_notification", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class _CaptureHandler(BaseHTTPRequestHandler):
    body = b""
    content_type = ""
    request_path = ""

    def do_POST(self) -> None:
        type(self).request_path = self.path
        type(self).body = self.rfile.read(int(self.headers["Content-Length"]))
        type(self).content_type = self.headers.get("Content-Type", "")
        response = b'{"status":"ok","retcode":0}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)

    def log_message(self, format: str, *args: object) -> None:
        pass


class RequestJsonEncodingTests(unittest.TestCase):
    def test_chinese_payload_is_ascii_on_wire_and_round_trips(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _CaptureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            payload = {"message": "中文不会变成问号"}
            MODULE.request_json(
                f"http://127.0.0.1:{server.server_port}/send_group_msg",
                payload=payload,
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

        self.assertTrue(_CaptureHandler.body.isascii())
        self.assertIn(b"\\u4e2d\\u6587", _CaptureHandler.body)
        self.assertEqual(json.loads(_CaptureHandler.body), payload)
        self.assertEqual(_CaptureHandler.content_type, "application/json; charset=utf-8")

    def test_onebot_conversation_can_override_notification_group(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _CaptureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.dict(os.environ, {
                "QQ_ONEBOT_BASE_URL": f"http://127.0.0.1:{server.server_port}",
                "QQ_ONEBOT_ACCESS_TOKEN": "test-token",
                "QQ_GROUP_ID": "999",
            }):
                MODULE.send_onebot11("群聊回复", 5, group_id="123")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

        payload = json.loads(_CaptureHandler.body)
        self.assertEqual(payload["group_id"], "123")
        self.assertEqual(payload["message"], "群聊回复")


class AttachmentTests(unittest.TestCase):
    def _server(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _CaptureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread

    def test_onebot_image_is_sent_as_base64_segment(self) -> None:
        server, thread = self._server()
        try:
            with tempfile.TemporaryDirectory() as directory:
                image = Path(directory, "shot.png")
                image.write_bytes(b"test-image")
                with patch.dict(os.environ, {
                    "QQ_ONEBOT_BASE_URL": f"http://127.0.0.1:{server.server_port}",
                    "QQ_ONEBOT_ACCESS_TOKEN": "test-token",
                    "QQ_GROUP_ID": "999",
                }):
                    MODULE.send_onebot11_image(image, 5, group_id="123")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

        payload = json.loads(_CaptureHandler.body)
        self.assertEqual(_CaptureHandler.request_path, "/send_group_msg")
        self.assertEqual(payload["group_id"], "123")
        encoded = payload["message"][0]["data"]["file"].removeprefix("base64://")
        self.assertEqual(base64.b64decode(encoded), b"test-image")

    def test_onebot_file_uses_group_upload_endpoint(self) -> None:
        server, thread = self._server()
        try:
            with tempfile.TemporaryDirectory() as directory:
                artifact = Path(directory, "report.txt")
                artifact.write_text("ok", encoding="utf-8")
                with patch.dict(os.environ, {
                    "QQ_ONEBOT_BASE_URL": f"http://127.0.0.1:{server.server_port}",
                    "QQ_ONEBOT_ACCESS_TOKEN": "test-token",
                    "QQ_GROUP_ID": "999",
                }):
                    MODULE.upload_onebot11_group_file(
                        artifact, 5, group_id="456", name="result.txt"
                    )
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

        payload = json.loads(_CaptureHandler.body)
        self.assertEqual(_CaptureHandler.request_path, "/upload_group_file")
        self.assertEqual(payload["group_id"], "456")
        self.assertEqual(payload["name"], "result.txt")
        self.assertTrue(Path(payload["file"]).is_absolute())

    def test_attachment_root_rejects_outside_file(self) -> None:
        with tempfile.TemporaryDirectory() as allowed, tempfile.TemporaryDirectory() as outside:
            artifact = Path(outside, "secret.txt")
            artifact.write_text("no", encoding="utf-8")
            with patch.dict(os.environ, {"QQ_ATTACHMENT_ROOTS": allowed}):
                with self.assertRaises(MODULE.NotificationError):
                    MODULE.validate_attachment(artifact)


class MessageStyleTests(unittest.TestCase):
    def test_message_uses_kalium_formal_style(self) -> None:
        message = MODULE.build_message("修改 QQ 通知 skill", "已更新为正式常驻助手风格。")

        self.assertEqual(
            message,
            "kalium 完成通知\n"
            "任务：修改 QQ 通知 skill\n"
            "结果：已更新为正式常驻助手风格。\n"
            "以上为自动完成通知。",
        )

    def test_custom_assistant_name(self) -> None:
        with patch.dict(os.environ, {"QQ_ASSISTANT_NAME": "星河"}):
            message = MODULE.build_message("任务", "完成。")
        self.assertTrue(message.startswith("星河 完成通知\n"))


class PersistedEnvironmentTests(unittest.TestCase):
    def test_explicit_environment_file_loads_missing_qq_values_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "environment.json")
            path.write_text(json.dumps({
                "QQ_TEST_PERSISTED": "from-file",
                "QQ_TEST_EXISTING": "from-file",
                "IGNORED_VALUE": "not-loaded",
            }), encoding="utf-8")
            with patch.dict(os.environ, {
                "QQ_ASSISTANT_ENV_FILE": str(path),
                "QQ_TEST_EXISTING": "from-process",
            }, clear=False):
                os.environ.pop("QQ_TEST_PERSISTED", None)
                os.environ.pop("IGNORED_VALUE", None)
                MODULE.load_persisted_environment()
                self.assertEqual(os.environ["QQ_TEST_PERSISTED"], "from-file")
                self.assertEqual(os.environ["QQ_TEST_EXISTING"], "from-process")
                self.assertNotIn("IGNORED_VALUE", os.environ)
            os.environ.pop("QQ_TEST_PERSISTED", None)


if __name__ == "__main__":
    unittest.main()
