import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "codex-autotitle"
sys.path.insert(0, str(PLUGIN))
import autotitle as app
import bridge
from bridge import Problem, Server
from timeline import clean, first_line_title, human, timeline


class FakeServer:
    def __init__(self, info):
        self.info = info

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def read(self, sid):
        return self.info.copy()

    def rename(self, sid, title):
        self.info["name"] = title


class TestAutoTitle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.sid = str(uuid4())
        self.path = self.home / "sessions" / "2026" / "01" / "01" / (
            "rollout-2026-01-01T12-00-00-" + self.sid + ".jsonl")
        self.path.parent.mkdir(parents=True)
        self.info = dict(id=self.sid, source="vscode", thread_source="user",
                         originator="Codex Desktop", timestamp="2026-01-01T12:00:00.000Z",
                         cwd=str(self.home), cli_version="0.180.0", model_provider="openai")
        self.write("session_meta", **self.info)
        self.info.update(path=str(self.path), name="帮我做统计")
        self.server = FakeServer(self.info)
        patches = patch.multiple(app, HOME=self.home, DATA=self.home / "autotitle",
                                 Server=lambda: self.server)
        patches.start()
        self.addCleanup(patches.stop)
        model = patch.object(app, "summarize", return_value={
            "changed": True, "title": "天气统计", "summary": "按月统计气温"})
        self.model = model.start()
        self.addCleanup(model.stop)
        self.cfg = app.settings()

    def write(self, kind, **payload):
        with self.path.open("a", encoding="utf-8") as out:
            print(json.dumps(dict(timestamp="2026-01-01T12:00:00.000Z",
                                  type=kind, payload=payload)), file=out)

    def turn(self, user="帮我做统计", finished=True):
        tid = str(uuid4())
        self.write("event_msg", type="task_started", turn_id=tid)
        self.write("response_item", type="message", role="user",
                   content=[dict(type="input_text", text=user)])
        self.write("response_item", type="function_call_output", output="PRIVATE_OUTPUT")
        if finished:
            self.write("event_msg", type="task_complete", turn_id=tid, last_agent_message="完成")
        return dict(hook_event_name="Stop", session_id=self.sid, turn_id=tid,
                    transcript_path=str(self.path), last_assistant_message="完成")

    def act(self, action="hook", event=None, index=None):
        return app.process(action, self.sid, self.cfg, event, index)

    def advance(self, n):
        for _ in range(n):
            self.act(event=self.turn())

    def test_summary_pins_luna_low_without_default_model_retry(self):
        with patch.object(bridge, "codex", return_value="codex"), \
                patch.object(bridge.subprocess, "run") as run:
            run.return_value.returncode = 1
            with self.assertRaisesRegex(Problem, "model_failed"):
                bridge.summarize({"turns": []}, self.cfg)
            run.assert_called_once()
            cmd = run.call_args.args[0]
            self.assertEqual(cmd[cmd.index("--model") + 1], "gpt-5.6-luna")
            self.assertEqual(cmd[cmd.index("--effort") + 1], "low")

    def test_fifth_turn_and_rolling_window(self):
        self.advance(4)
        self.assertFalse(self.model.called)
        event = self.turn()
        self.act(event=event)
        self.act(event=event)
        self.assertEqual(self.model.call_count, 1)
        self.assertEqual(self.info["name"], "天气统计")
        self.model.return_value.update(changed=False, title="新名")
        self.advance(5)
        data = self.model.call_args.args[0]
        self.assertEqual(len(data["turns"]), 5)
        self.assertNotIn("PRIVATE_OUTPUT", str(data))
        self.assertEqual(data["summary"], "按月统计气温")
        self.assertEqual(self.info["name"], "天气统计")

    def test_history_limit_restore_lock(self):
        self.turn()
        for i in range(7):
            self.model.return_value.update(title="项目" + str(i))
            self.act("update")
        self.assertEqual([r["title"] for r in self.act("history")],
                         ["项目5", "项目4", "项目3", "项目2", "项目1"])
        self.act("restore", index=2)
        self.assertEqual(self.info["name"], "项目4")
        self.assertTrue(self.act("status")["locked"])
        self.act("unlock")
        self.assertFalse(self.act("status")["locked"])

    def test_external_change_before_check(self):
        self.advance(3)
        self.info["name"] = "用户自定义"
        self.advance(2)
        self.assertEqual(self.act("status")["reason"], "external_change")
        self.assertFalse(self.model.called)

    def test_external_change_during_model(self):
        def rename(*args):
            self.info["name"] = "保留我的标题"
            return self.model.return_value
        self.model.side_effect = rename
        self.advance(5)
        self.assertEqual(self.info["name"], "保留我的标题")
        self.assertTrue(self.act("status")["locked"])

    def test_lock_while_summarizing(self):
        def lock(*args):
            self.act("lock")
            return self.model.return_value
        self.model.side_effect = lock
        self.advance(5)
        self.assertEqual(self.info["name"], "帮我做统计")
        self.assertTrue(self.act("status")["locked"])

    def test_existing_custom_title(self):
        self.turn()
        self.info["name"] = "个人命名"
        self.advance(6)
        self.assertTrue(self.act("status")["locked"])
        self.assertFalse(self.model.called)

    def test_old_first_line_title(self):
        self.turn()
        self.advance(5)
        self.assertEqual(self.model.call_count, 1)
        self.assertTrue(first_line_title("hello world hello…", "hello world hello again"))

    def test_manual_resets_counter_and_skips_control_turn(self):
        self.advance(3)
        event = self.turn("帮我更新标题", False)
        self.model.return_value["changed"] = False
        self.act("update")
        self.act(event=event)
        self.assertNotIn("更新标题", str(self.model.call_args))
        self.assertEqual(self.act("status")["remaining"], 5)
        self.assertEqual(self.info["name"], "天气统计")

    def test_error_retry(self):
        self.model.side_effect = Problem("model_failed")
        with self.assertRaises(Problem):
            self.advance(5)
        self.assertEqual(self.act("status")["last_error"], "model_failed")
        self.assertEqual(self.info["name"], "帮我做统计")
        self.model.side_effect = None
        self.advance(5)
        self.assertEqual(self.info["name"], "天气统计")

    def test_sensitive_filter(self):
        for secret in ["sk-123456789", "token=abc123", "password: abc123", "Bearer abc123",
                       "a@foo.com", "github_pat_123456789", "密钥：123456"]:
            self.assertNotIn(secret, clean(secret))
        self.turn("写一个脚本 " + chr(96)*3 + "print(456)" + chr(96)*3)
        self.assertNotIn("456", timeline(self.path, 5)[-1][0]["user"])

    def test_bad_output(self):
        for title in ["", "sk-ABC123456", "  ", "测试\u202e"]:
            with self.assertRaises(Problem):
                app.validate_result(dict(title=title, changed=True, summary="ok"), self.cfg)

    def test_ignore_automation_and_missing_source(self):
        self.assertFalse(human(dict(source="vscode")))
        for source in ["exec", {"subAgent": "review"}, "unknown"]:
            self.assertFalse(human(dict(source=source, thread_source="user")))
        self.assertFalse(human(dict(source="vscode", thread_source="automation")))
        self.assertTrue(human(self.info))

    def test_wrong_session(self):
        event = self.turn()
        event["transcript_path"] = str(self.home / "bogus.jsonl")
        with self.assertRaises((OSError, Problem)):
            self.act(event=event)
        with self.assertRaises(Problem):
            app.process("lock", "../evil", self.cfg)

    def test_config(self):
        with self.assertRaises(Problem):
            app.settings({"interval": 0})
        self.cfg = app.settings({"enabled": False, "interval": 1})
        self.advance(2)
        self.assertFalse(self.model.called)

    def test_hook_silent_child_guard(self):
        env = dict(os.environ, CODEX_HOME=str(self.home), AUTOTITLE_CHILD="1")
        p = subprocess.run([sys.executable, "-I", "-B", str(PLUGIN / "autotitle.py"), "hook"],
                           input=b"invalid", capture_output=True, env=env)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
        self.assertFalse((app.DATA / "diagnostics.log").exists())

    def test_no_secret_in_state(self):
        self.info["name"] = "token=very_secret"
        self.advance(5)
        content = (app.DATA / "threads" / (self.sid + ".json")).read_text("utf-8")
        self.assertNotIn("very_secret", content)
        self.assertNotIn("very_secret", str(self.model.call_args))

    def test_early_stop_and_non_stop(self):
        event = self.turn()
        self.act(event=event | {"stop_hook_active": True})
        self.act(event=event | {"hook_event_name": "SubagentStop"})
        self.act(event=event | {"transcript_path": None})
        self.assertEqual(self.act("status")["remaining"], 5)

    @unittest.skipUnless(os.getenv("TEST_CODEX") == "1" and os.name == "nt",
                         "Windows launcher integration")
    def test_windows_stop_launcher(self):
        root = self.home / "installed plugin"
        shutil.copytree(PLUGIN, root)
        event = self.turn()
        env = dict(os.environ, CODEX_HOME=str(self.home), USERPROFILE=str(self.home),
                   HOME=str(self.home), PLUGIN_ROOT=str(root))
        env.pop("AUTOTITLE_CHILD", None)
        command = json.loads((root / "hooks/hooks.json").read_text("utf-8-sig"))[
            "hooks"]["Stop"][0]["hooks"][0]["command"]
        result = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", command],
                                env=env, cwd=self.home, input=json.dumps(event).encode(),
                                capture_output=True, timeout=30)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
        self.assertEqual(self.act("status")["remaining"], 4)
        self.assertFalse((app.DATA / "diagnostics.log").exists())

    @unittest.skipUnless(os.getenv("TEST_CODEX") == "1", "optional real app-server")
    def test_offline_app_server(self):
        # Only a synthetic rollout in a private, empty Codex home. No model requests.
        env = dict(CODEX_HOME=str(self.home), USERPROFILE=str(self.home), HOME=str(self.home))
        with patch.dict(os.environ, env), patch.object(app, "Server", Server):
            with Server() as server:
                server.rename(self.sid, "帮我做统计")
            self.advance(5)
            with Server() as server:
                self.assertEqual(server.read(self.sid)["name"], "天气统计")


if __name__ == "__main__":
    unittest.main()
