from __future__ import annotations

import importlib.util
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts" / "install_qq_codex_assistant.py"
SPEC = importlib.util.spec_from_file_location("install_qq_codex_assistant", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class UnixInstallerTests(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "POSIX permission bits")
    def test_private_environment_is_mode_600(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "private", "environment.json")
            MODULE.write_private_json(path, {"QQ_TOKEN": "secret"})
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"QQ_TOKEN": "secret"})

    def test_napcat_update_preserves_existing_endpoints_and_backs_up(self) -> None:
        package = Path(__file__).parents[1]
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory)
            destination = config_dir / "onebot11_123456.json"
            destination.write_text(json.dumps({
                "network": {"httpServers": [{"name": "Existing", "port": 8080}]}
            }), encoding="utf-8")
            result, url = MODULE.configure_napcat({
                "botQq": "123456",
                "napcatConfigDir": str(config_dir),
                "onebotHost": "127.0.0.1",
                "onebotPort": 3000,
            }, package / "skill" / "qq-codex-assistant", "test-token")
            data = json.loads(result.read_text(encoding="utf-8"))
            names = [item["name"] for item in data["network"]["httpServers"]]
            self.assertEqual(names, ["Existing", "Codex QQ Assistant"])
            self.assertEqual(url, "http://127.0.0.1:3000")
            self.assertEqual(len(list(config_dir.glob("onebot11_123456.json.bak-*"))), 1)

    def test_systemd_values_are_quoted(self) -> None:
        self.assertEqual(MODULE.systemd_quote('/tmp/a b/"c"'), '"/tmp/a b/\\"c\\""')


if __name__ == "__main__":
    unittest.main()
