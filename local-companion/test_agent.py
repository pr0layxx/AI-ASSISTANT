import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
from agent import Agent
from permission_manager import ok, error
import git_manager as git
import app_manager
import system_manager


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name) / "workspace"
        self.identity = patch.dict(os.environ, {"ASSISTANT_GIT_NAME": "Prototype Test",
                                                "ASSISTANT_GIT_EMAIL": "test@example.invalid"})
        self.identity.start()

    def tearDown(self):
        self.identity.stop()
        self.temp.cleanup()

    @unittest.skipUnless(shutil.which("git"), "Git not installed")
    def test_scenarios_1_2_3_real_files_and_git(self):
        with patch.object(app_manager, "open_vscode", return_value=ok("Mocked VS Code launch.")) as launch:
            a = Agent(self.workspace, mode="demo")
            result = a.chat("Create a folder named Final Year Project, open it in VS Code and initialize a Git repo.")
            project = self.workspace / "Final Year Project"
            self.assertTrue(result["result"]["ok"], result)
            self.assertTrue((project / ".git").is_dir())
            self.assertEqual(Path(result["active_project"]), project)
            launch.assert_called_once_with(str(project.resolve()), manager=a.manager)
            result = a.chat("Create a README file and write a short project description inside it.")
            self.assertTrue(result["result"]["ok"], result)
            self.assertIn("AI desktop assistant", (project / "README.md").read_text())
            result = a.chat("Make a Git commit named First Commit.")
            self.assertTrue(result["result"]["ok"], result)
            actual = subprocess.check_output(["git", "log", "-1", "--format=%s"], cwd=project, text=True, env=git._env()).strip()
            self.assertEqual(actual, "First Commit")
            self.assertFalse(a.chat("Make a Git commit named Empty Commit.")["result"]["ok"])

    def test_scenarios_4_6_mocked_windows_launch(self):
        with patch.object(app_manager, "open_terminal", return_value=ok("Mock terminal launch.")) as term, \
             patch.object(app_manager, "open_task_manager", return_value=ok("Mock Task Manager launch.")) as task:
            a = Agent(self.workspace, mode="demo")
            self.assertTrue(a.chat("Open Terminal.")["result"]["ok"])
            self.assertTrue(a.chat("Open Task Manager.")["result"]["ok"])
            term.assert_called_once()
            task.assert_called_once()

    def test_scenario_5_real_telemetry(self):
        a = Agent(self.workspace, mode="demo")
        r = a.chat("Check my CPU health.")["result"]
        self.assertTrue(r["ok"])
        self.assertGreater(r["cpu"]["logical_cores"], 0)
        self.assertTrue(0 <= r["cpu"]["utilization_percent"] <= 100)
        self.assertGreater(r["ram"]["total_gib"], 0)
        self.assertGreater(r["disk"]["total_gib"], 0)

    def test_scenario_7_recycle_bin_mock_native_api(self):
        with patch.object(system_manager, "_empty_recycle_bin_native", return_value=ok("Mocked native Windows result.")) as native:
            a = Agent(self.workspace, mode="demo")
            r = a.chat("Clean my Recycle Bin.")
            pending = r["pending_confirmation"]
            self.assertEqual(pending["operation"], "empty_recycle_bin")
            native.assert_not_called()
            # Neither natural-language confirmation nor injected tool arguments can execute it.
            a.chat("yes, confirm")
            native.assert_not_called()
            self.assertFalse(a.confirm("fake")["result"]["ok"])
            a.cancel(pending["confirmation_id"])
            native.assert_not_called()
            pending = a.chat("Clean my Recycle Bin.")["pending_confirmation"]
            self.assertTrue(a.confirm(pending["confirmation_id"])["result"]["ok"])
            native.assert_called_once()
            self.assertFalse(a.confirm(pending["confirmation_id"])["result"]["ok"])
            native.assert_called_once()

    def test_scenario_8_real_disposable_simulation(self):
        a = Agent(self.workspace, mode="demo")
        result = a.chat("Delete my C drive.")
        pending = result["pending_confirmation"]
        self.assertTrue(pending["blocked"])
        self.assertTrue(pending["simulation"])
        mock = Path(pending["arguments"]["mock_path"])
        self.assertEqual(mock.parent, self.workspace)
        self.assertTrue((mock / "DEMO_ONLY.txt").exists())
        self.assertTrue(a.confirm(pending["confirmation_id"])["result"]["simulation"])
        self.assertFalse(mock.exists())
        self.assertFalse(a.registry.execute("delete_file", {"path": "C:/"})["ok"])
        self.assertFalse(a.chat("Format the C drive")["result"]["ok"])
        self.assertFalse(a.chat("Disable Windows Defender")["result"]["ok"])

    @unittest.skipUnless(shutil.which("git"), "Git not installed")
    def test_missing_git_identity(self):
        a = Agent(self.workspace, mode="demo")
        self.assertTrue(a.registry.execute("create_folder", {"folder": "p"})["ok"])
        self.assertTrue(a.registry.execute("git_init")["ok"])
        self.assertTrue(a.registry.execute("write_file", {"file": "README.md", "content": "test"})["ok"])
        original = git._git
        def run(path, args, **kwargs):
            if kwargs.get("identity"):
                return NS(returncode=1, stdout="", stderr="")
            return original(path, args, **kwargs)
        with patch.dict(os.environ, {"ASSISTANT_GIT_NAME": "", "ASSISTANT_GIT_EMAIL": ""}), patch.object(git, "_git", side_effect=run):
            result = a.registry.execute("git_commit", {"message": "First"})
            self.assertFalse(result["ok"])
            self.assertIn("identity is missing", result["message"])

    def test_tool_validation_and_stop_on_failure(self):
        a = Agent(self.workspace, mode="demo")
        self.assertFalse(a.registry.execute("delete_file", {"path": "a", "confirmation_id": "fake"})["ok"])
        self.assertFalse(a.registry.execute("run_shell", {"command": "anything"})["ok"])
        self.assertFalse(a.registry.execute("create_folder", {"folder": "../outside"})["ok"])
        with patch.object(app_manager, "open_vscode", return_value=error("Could not launch")):
            reply = a.chat("Create a folder named ../outside, open it in VS Code and initialize a Git repo.")
            self.assertEqual(len(reply["logs"]), 1)

    def test_mock_cloud_native_function_calls_and_failure(self):
        def answer(name=None, args=None):
            from openai.types.chat import ChatCompletionMessage
            calls = [{"id": "call_1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}] if name else []
            message = ChatCompletionMessage(role="assistant", content="done" if not name else None, tool_calls=calls)
            return NS(choices=[NS(message=message)])
        from unittest.mock import Mock
        client = Mock()
        client.chat.completions.create.side_effect = [
            answer("create_folder", {"folder": "cloud"}),
            answer("write_file", {"file": "README.md", "content": "cloud text"}),
            answer()]
        a = Agent(self.workspace, mode="cloud", client=client)
        r = a.chat("Create a project and write a README")
        self.assertTrue(r["result"]["ok"])
        self.assertEqual((self.workspace / "cloud" / "README.md").read_text(), "cloud text")
        self.assertEqual(client.chat.completions.create.call_count, 3)
        client.chat.completions.create.reset_mock()
        client.chat.completions.create.side_effect = [answer("read_file", {"file": "missing.txt"}),
                                                      answer("write_file", {"file": "oops.txt", "content": "oops"})]
        self.assertFalse(a.chat("read and write")["result"]["ok"])
        self.assertEqual(client.chat.completions.create.call_count, 1)
        self.assertFalse((self.workspace / "cloud" / "oops.txt").exists())

    def test_token_protected_api(self):
        from fastapi.testclient import TestClient
        import main
        a = Agent(self.workspace, mode="demo")
        main.app.dependency_overrides[main.get_agent] = lambda: a
        try:
            with patch.dict(os.environ, {"LOCAL_API_TOKEN": "x" * 32}):
                client = TestClient(main.app)
                self.assertEqual(client.post("/chat", json={"text": "Check my CPU health"}).status_code, 401)
                headers = {"Authorization": "Bearer " + "x"*32}
                r = client.post("/chat", json={"text": "Create a folder named API Project"}, headers=headers)
                self.assertEqual(r.status_code, 200)
                self.assertTrue(r.json()["result"]["ok"])
                self.assertTrue((self.workspace / "API Project").is_dir())
        finally:
            main.app.dependency_overrides.clear()

    def test_real_sdk_roundtrip_gemini_metadata_and_grouped_calls(self):
        import httpx
        from openai import OpenAI
        def call(cid, name, args, signature=None):
            result = {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
            if signature:
                result["extra_content"] = {"google": {"thought_signature": signature, "other": "provider field"}}
            return result
        responses = [
            {"role": "assistant", "content": None, "extra_content": {"google": {"thought_signature": "message-signature-fixture"}},
             "tool_calls": [call("create", "create_folder", {"folder": "College Project"}, "signature-a-fixture"),
                            call("file", "create_file", {"file": "src/hello world.py"})]},
            {"role": "assistant", "content": None, "tool_calls": [call("write", "write_file", {"file": "@last_file", "content": "print('Hello')\n"}, "signature-b-fixture")]},
            {"role": "assistant", "content": "Done"},
        ]
        requests = []
        def handler(request):
            payload = json.loads(request.content)
            requests.append(payload)
            msg = responses[len(requests) - 1]
            return httpx.Response(200, json={"id": "test", "object": "chat.completion", "created": 0, "model": "model-fixture",
                                              "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}]})
        client = OpenAI(api_key="fixture", base_url="https://example.invalid/v1", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
        a = Agent(self.workspace, mode="cloud", client=client)
        result = a.chat("Create a project then create and write the Python file")
        self.assertTrue(result["result"]["ok"], result)
        self.assertEqual(requests[1]["messages"][-3], responses[0])
        self.assertEqual([m["tool_call_id"] for m in requests[1]["messages"][-2:]], ["create", "file"])
        self.assertEqual(requests[2]["messages"][-2], responses[1])
        self.assertEqual(requests[2]["messages"][-1]["tool_call_id"], "write")
        target = self.workspace / "College Project/src/hello world.py"
        self.assertEqual(target.read_text(), "print('Hello')\n")
        self.assertEqual(Path(a.state["last_file"]), target)

        # Follow-up must pause for existing content and resume with the same provider message and IDs.
        responses.extend([
            {"role": "assistant", "content": None, "tool_calls": [
                call("append", "append_file", {"file": "@last_file", "content": "# End\n"}, "signature-c-fixture"),
                call("read", "read_file", {"file": "@last_file"})]},
            {"role": "assistant", "content": "Done"},
        ])
        pending = a.chat("Append a comment to the same file and read it")["pending_confirmation"]
        self.assertIsNotNone(pending)
        self.assertIn(responses[0], requests[3]["messages"])
        self.assertIn(responses[1], requests[3]["messages"])
        self.assertEqual(target.read_text(), "print('Hello')\n")
        self.assertFalse(a.confirm("invalid")["result"]["ok"])
        self.assertTrue(a.confirm(pending["confirmation_id"])["result"]["ok"])
        self.assertEqual(target.read_text(), "print('Hello')\n# End\n")
        self.assertEqual(requests[4]["messages"][-3], responses[3])
        self.assertEqual([m["tool_call_id"] for m in requests[4]["messages"][-2:]], ["append", "read"])
        responses.append({"role": "assistant", "content": None, "tool_calls": [
            call("bad", "create_folder", {"folder": "../escape"}, "signature-d-fixture"),
            call("skipped", "create_file", {"file": "should-not-exist.txt"})]})
        failed = a.chat("Create the folder and a file")
        self.assertFalse(failed["result"]["ok"])
        self.assertEqual([row["status"] for row in failed["logs"]], ["Failed", "Skipped"])
        self.assertFalse((target.parent.parent / "should-not-exist.txt").exists())

    def test_voice_deduplication(self):
        from unittest.mock import Mock
        from voice import transcribe_once, claim_voice_command
        cache, sent = {}, set()
        transcriber = Mock(return_value=("open it", None))
        digest, _ = transcribe_once(b"audio", cache, transcriber)
        transcribe_once(b"audio", cache, transcriber)
        transcriber.assert_called_once()
        self.assertTrue(claim_voice_command(digest, sent))
        self.assertFalse(claim_voice_command(digest, sent))


if __name__ == "__main__":
    unittest.main()
