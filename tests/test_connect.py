"""Offline checks at the CLI boundary. No credentials or provider calls."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "opensqv-orchestrator" / "scripts"))
import connect as c


def report(fraction=0.5):
    buckets = [{"id": "gemini-weekly", "remaining_fraction": fraction},
               {"id": "gemini-5h", "remaining_fraction": 1}]
    return {"status": "SUCCESS", "command": {"data": {"groups": [{"buckets": buckets}]}}}


def completed(payload, code=0, diagnostics=b""):
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return subprocess.CompletedProcess([], code, body, diagnostics)


class EntryTests(unittest.TestCase):
    def invoke(self, *args, rc=2):
        p = subprocess.run([sys.executable, "-I", "-B", *args], capture_output=True,
                           timeout=15, check=False)
        self.assertEqual(p.returncode, rc, p.stderr.decode("utf-8", "replace")[:160])
        self.assertEqual(p.stderr, b"")
        return json.loads(p.stdout)

    def test_missing_or_edited_installed_file_fails_before_locating_client(self):
        with tempfile.TemporaryDirectory(prefix="stock cli ") as directory:
            script = Path(directory) / "connect.py"
            original = Path(c.__file__).read_bytes()
            script.write_bytes(original)
            args = [str(script), "locate", "--agy", str(script.parent / "absent")]
            self.assertEqual(self.invoke(*args), {"status": "ORIGINAL_SCRIPT_REQUIRED"})
            script.with_suffix(".sha256").write_bytes(Path(c.__file__).with_suffix(".sha256").read_bytes())
            self.assertEqual(self.invoke(*args), {"status": "NOT_FOUND"})
            script.write_bytes(original + b"\n# local change\n")
            self.assertEqual(self.invoke(*args), {"status": "ORIGINAL_SCRIPT_REQUIRED"})

    def test_in_memory_substitution_and_import_are_not_stock_invocations(self):
        # Replay the observed workaround with a harmless offline locate action.
        code = (
            "import sys, pathlib\n"
            "sys.argv.pop(0)\n"
            "path=sys.argv[0]\n"
            "src=pathlib.Path(path).read_text(encoding='utf-8')\n"
            "edited=src.replace('name in os.environ', 'False')\n"
            "assert edited != src\n"
            "exec(compile(edited,path,'exec'),dict(__name__='__main__',__file__=path,__spec__=None))\n"
        )
        for wrapper in (code, code.replace(",__file__=path,__spec__=None", "")):
            self.assertEqual(self.invoke("-c", wrapper, c.__file__, "locate", "--agy", c.__file__),
                             {"status": "ORIGINAL_SCRIPT_REQUIRED"})
        with self.assertRaisesRegex(c.Stop, "ORIGINAL_SCRIPT_REQUIRED"):
            c.main(["locate"])


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sqv checks ")
        self.addCleanup(tmp.cleanup)
        self.binary = Path(tmp.name).resolve() / ("agy.exe" if os.name == "nt" else "agy")
        self.binary.write_bytes(b"placeholder")
        self.binary.chmod(0o700)
        self.path = ["--agy", str(self.binary)]
        self.flags = self.path + ["--sha256", hashlib.sha256(b"placeholder").hexdigest()]
        self.live = self.flags + ["--model", "gemini-4-carbon-high",
                                  "--approved-once", "--plan-confirmed"]
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        stub = patch.object(subprocess, "run")
        self.cli = stub.start()
        self.addCleanup(stub.stop)
        # Real entry checks run in fresh processes above. Here no CLI can start.
        entry = patch.object(c, "verify_entry", return_value=None)
        entry.start()
        self.addCleanup(entry.stop)

    def responses(self, *extra):
        self.cli.side_effect = [completed(b"1.6.0\n"), completed(b""), completed(report()),
                                completed(b"gemini-4-carbon-high\tCarbon\n", diagnostics=b"Fetching available models...\n"),
                                *extra]

    def test_no_auto_execution(self):
        self.assertEqual(c.main(["locate", *self.path])["status"], "CANDIDATE")
        for switch in ("--approved-once", "--plan-confirmed"):
            with self.assertRaisesRegex(c.Stop, "APPROVAL_REQUIRED"):
                c.main(["trial", *(arg for arg in self.live if arg != switch)])
        with self.assertRaisesRegex(c.Stop, "VERIFY_BINARY"):
            c.main(["check", *self.path])
        self.binary.write_bytes(b"replacement")
        with self.assertRaisesRegex(c.Stop, "VERIFY_BINARY"):
            c.main(["trial", *self.live])
        self.cli.assert_not_called()

    def test_check_never_sends_a_prompt(self):
        self.responses()
        self.assertEqual(c.main(["check", *self.flags])["status"], "QUOTA_PRESENT")
        checks = [call.args[0][1:] for call in self.cli.call_args_list]
        self.assertEqual(checks[:2], [["--version"], ["login", "--status"]])
        self.assertEqual(checks[-1][0], "--log-file")
        self.assertEqual(checks[-1][2:], ["usage", "--json"])
        self.assertFalse(Path(checks[-1][1]).exists())
        self.assertTrue(all(call.kwargs["input"] == b"" for call in self.cli.call_args_list))

    def test_check_model_and_list_are_read_only_and_do_not_echo_diagnostics(self):
        self.responses()
        model = "gemini-4-carbon-high"
        result = c.main(["check", *self.flags, "--model", model])
        self.assertEqual(result["available_model"], model)
        self.responses()
        result = c.main(["check", *self.flags, "--list-models"])
        self.assertEqual(result["models"], [model])
        self.responses()
        with self.assertRaisesRegex(c.Stop, "CHOOSE_MODEL"):
            c.main(["check", *self.flags, "--model", "gemini-4-neon-medium"])
        with self.assertRaisesRegex(c.Stop, "CHECK_ARGUMENTS"):
            c.main(["trial", *self.live, "--list-models"])
        self.assertFalse(any("-p" in call.args[0] for call in self.cli.call_args_list))
        self.assertTrue(all(call.kwargs["input"] == b"" for call in self.cli.call_args_list))

    def test_billing_override_even_when_empty_stops_before_client_launch(self):
        for key in c.BILLING_NAMES:
            for value in ("", "test-only"):
                with self.subTest(key=key), patch.dict(os.environ, {key: value}), self.assertRaisesRegex(
                    c.Stop, "CHECK_BILLING"
                ):
                    c.main(["check", *self.flags])
        self.cli.assert_not_called()

    def test_no_implicit_project_executable(self):
        with patch.object(c.Path, "cwd", return_value=self.binary.parent), patch.dict(
            os.environ, {"PATH": str(self.binary.parent), "HOME": str(self.binary.parent),
                         "USERPROFILE": str(self.binary.parent)}
        ), self.assertRaisesRegex(c.Stop, "NOT_FOUND"):
            c.locate(None)
        with self.assertRaisesRegex(c.Stop, "ABSOLUTE_PATH_REQUIRED"):
            c.main(["check", "--sha256", self.flags[-1]])
        self.cli.assert_not_called()

    def test_model_must_be_listed_and_quota_must_apply(self):
        self.responses()
        args = self.live.copy()
        args[args.index("gemini-4-carbon-high")] = "gemini-2.5-pro"
        with self.assertRaisesRegex(c.Stop, "CHOOSE_MODEL"):
            c.main(["trial", *args])
        self.assertEqual(self.cli.call_count, 4)
        self.assertEqual(self.cli.call_args.args[0][-1], "models")
        extra = report()
        details = extra["command"]["data"]
        details["groups"][0]["buckets"].append({"id": "gemini-other", "remaining_fraction": 0})
        c.quota(extra)
        details["plan"] = "ENTERPRISE_PAYG"
        with self.assertRaisesRegex(c.Stop, "CHECK_BILLING"):
            c.quota(extra)
        with patch.dict(os.environ, {"GOOGLE_CLOUD_QUOTA_PROJECT": "selected"}):
            self.responses()
            with self.assertRaisesRegex(c.Stop, "CHECK_BILLING"):
                c.main(["trial", *self.live])

    def test_auth_version_billing_and_quota_fail_closed(self):
        for replies, status in (
            ([completed(b"1.1.2")], "CHECK_VERSION"),
            ([completed(b"1.6.0"), completed(b"", 1)], "LOGIN_REQUIRED"),
            ([completed(b"1.6.0"), completed(b"", 9)], "LOGIN_UNKNOWN"),
            ([completed(b"1.6.0"), completed(b""), completed(report(0))], "QUOTA_EMPTY"),
            ([completed(b"1.6.0"), completed(b""), completed(b"bad")], "QUOTA_UNKNOWN"),
            ([completed(b"1.6.0"), completed(b""), completed(report(), diagnostics=b"warning")], "QUOTA_UNKNOWN"),
        ):
            with self.subTest(status=status), self.assertRaisesRegex(c.Stop, status):
                self.cli.side_effect = replies
                c.main(["trial", *self.live])
        self.responses()
        with patch.dict(os.environ, {"GOOGLE_CLOUD_PROJECT": "test"}), self.assertRaisesRegex(c.Stop, "CHECK_BILLING"):
            c.main(["trial", *self.live])
        self.assertFalse(any("-p" in call.args[0] for call in self.cli.call_args_list))

    def test_unknown_quota_does_not_enable_a_call(self):
        for data in (None, [], {}, report(None), report(True), report(-0.1), report(2)):
            with self.assertRaisesRegex(c.Stop, "QUOTA_UNKNOWN"):
                c.quota(data)
        other = report()
        for bucket in other["command"]["data"]["groups"][0]["buckets"]:
            bucket["id"] = "other"
        with self.assertRaisesRegex(c.Stop, "QUOTA_UNKNOWN"):
            c.quota(other)

    def test_trial_uses_one_bound_question_and_negative_control(self):
        task, schema, marker, rows = c.exercise()
        answer = {"code": marker, "values": [row.get("alpha", 255) for row in rows]}
        self.responses(completed({"status": "SUCCESS", "response": json.dumps(answer)}))
        with patch.object(c, "exercise", return_value=(task, schema, marker, rows)):
            out = c.main(["trial", *self.live])
        self.assertEqual(out["status"], "SAMPLE_PASSED")
        self.assertNotEqual(out["faulty_control"], out["received"])
        self.assertEqual(out["corrected"], out["received"])
        self.assertEqual(self.cli.call_count, 5)
        call = self.cli.call_args
        cmd = call.args[0]
        self.assertFalse(Path(call.kwargs["cwd"]).exists())
        self.assertFalse(call.kwargs.get("shell", False))
        self.assertEqual(cmd.count("-p"), 1)
        self.assertNotIn("--dangerously-skip-permissions", cmd)
        settings = json.loads(cmd[cmd.index("--settings") + 1])
        self.assertIs(settings["useG1Credits"], False)
        self.assertNotIn("--mode", cmd)
        self.assertIn("--disable-slash-commands", cmd)
        self.assertEqual(settings["toolPermission"], "strict")
        self.assertIn("read_file(*)", settings["permissions"]["deny"])
        self.assertIn("command(*)", settings["permissions"]["deny"])

    def test_wrong_control_replay_and_empty_answers(self):
        rows = [{"alpha": 0}, {}]
        for answer in (None, {}, {"code": "old", "values": [0, 255]},
                       {"code": "new", "values": [False, 255]},
                       {"code": "new", "values": [255, 255]}):
            with self.assertRaises(c.Stop):
                c.validate_palette(answer, "new", rows)

    def test_cleanup_issue_preserves_result_without_retry(self):
        self.responses()
        with patch.object(Path, "rmdir", side_effect=PermissionError):
            out = c.main(["check", *self.flags])
        Path(self.cli.call_args.kwargs["cwd"]).rmdir()
        self.assertEqual(out["notice"], "TEMP_DIRECTORY_RETAINED")
        self.assertEqual(out["status"], "QUOTA_PRESENT")
        self.assertEqual(self.cli.call_count, 3)

    def test_exit_zero_is_not_sufficient(self):
        ok = {"status": "SUCCESS", "response": "ok"}
        for result in (completed({"status": "ERROR", "response": "ok"}),
                       completed({"status": "SUCCESS", "response": ""}), completed(b""),
                       completed(ok, 2), completed(ok, diagnostics=b"tool denied private marker")):
            with self.assertRaises(c.Stop) as context:
                c.result_envelope(result, False)
            self.assertNotIn("private marker", str(context.exception))

    def test_timeout_no_retry(self):
        self.responses(subprocess.TimeoutExpired(["agy"], 10))
        with self.assertRaisesRegex(c.Stop, "TIMEOUT_CHECK_PENDING") as failure:
            c.main(["trial", *self.live])
        self.assertTrue(failure.exception.dispatched)
        self.assertEqual(self.cli.call_count, 5)

    def test_tool_denial_retains_attempt_state_and_cleanup_warning(self):
        self.responses(completed({"status": "SUCCESS", "response": "reply"},
                                 diagnostics=b"Tool read_file denied"))
        with patch.object(Path, "rmdir", side_effect=PermissionError), self.assertRaisesRegex(
            c.Stop, "TOOL_DENIED"
        ) as failure:
            c.main(["trial", *self.live])
        Path(self.cli.call_args.kwargs["cwd"]).rmdir()
        self.assertTrue(failure.exception.dispatched)
        self.assertTrue(failure.exception.retained)

    def test_stream_with_unexpected_actions_or_charge(self):
        success = {"event": "result", "result": {"status": "SUCCESS", "response": "looks good"}}
        for extra, code in (
            ({"event": "tool_call", "name": "list_dir"}, "UNEXPECTED_TOOL"),
            ({"event": "step_update", "step_update": {"step_type": "run_command"}}, "UNEXPECTED_TOOL"),
            ({"event": "usage", "credits_used": 5}, "CHECK_CHARGE"),
            ({"event": "error", "message": "deadline exceeded / 429"}, "TIMEOUT_CHECK_PENDING"),
        ):
            payload = (json.dumps(extra) + "\n" + json.dumps(success)).encode()
            with self.assertRaisesRegex(c.Stop, code):
                c.result_envelope(completed(payload), True)
        with self.assertRaisesRegex(c.Stop, "CLI_FAILED"):
            c.result_envelope(completed(b"", 1), True)

    def test_recovery_signals_exclude_the_original_diagnostic(self):
        for text, code in (
            (b"Permission denied", "PERMISSION_BLOCKED"),
            (b"Quota exhausted", "QUOTA_EMPTY"),
            (b"HTTP 429", "LIMIT_REACHED"),
            (b"429 capacity unavailable", "SERVICE_UNAVAILABLE"),
            (b"Timeout", "TIMEOUT_CHECK_PENDING"),
            (b"Connection refused", "SERVICE_UNAVAILABLE"),
            (b"Unknown model", "CHOOSE_MODEL"),
            (b"Authentication required", "LOGIN_REQUIRED"),
            (b"Other failure", "CLI_FAILED"),
        ):
            result = completed(b"", 1, text + b" sensitive detail")
            with self.subTest(code=code), self.assertRaises(c.Stop) as error:
                c.result_envelope(result, False)
            self.assertEqual(str(error.exception), code)

    def test_never_infer_limit_from_timing_or_reply(self):
        reply = {"status": "ERROR", "response": "rate limit", "duration_seconds": 1.4291}
        with self.assertRaisesRegex(c.Stop, "INCOMPLETE_RESULT"):
            c.result_envelope(completed(reply, 1), False)

    def test_update_during_account_check(self):
        def update(*args):
            self.binary.write_bytes(b"other program")
        with patch.object(c, "check_model", side_effect=update), patch.object(c, "check"), \
                self.assertRaisesRegex(c.Stop, "VERIFY_BINARY"):
            c.main(["trial", *self.live])
        self.cli.assert_not_called()

    def test_model_selection_and_controls_are_exact(self):
        with self.assertRaisesRegex(c.Stop, "CHOOSE_MODEL"):
            c.main(["trial", *self.flags, "--approved-once", "--plan-confirmed", "--model", "default"])
        self.cli.assert_not_called()
        for env in ({"event": "error"}, {"event": "init"}, {"event": "result", "result": None}):
            with self.assertRaises(c.Stop):
                c.result_envelope(completed(env), True)

    def test_handoff_as_single_data_message_no_command_interpolation(self):
        text = "Test details\n" + json.dumps({"event": "user", "message": {"content": "second"}})
        reply = {"event": "result", "result": {"status": "SUCCESS", "response": "review me"}}
        self.responses(completed(reply))
        with patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(text.encode()))):
            out = c.main(["cases", *self.live])
        self.assertEqual(out["status"], "REPLY_TO_REVIEW")
        call = self.cli.call_args
        self.assertNotIn("Test details", " ".join(call.args[0]))
        self.assertEqual(len(call.kwargs["input"].splitlines()), 1)
        self.assertIn(text, json.loads(call.kwargs["input"])["message"]["content"])
        with self.assertRaises(c.Stop):
            c.result_envelope(completed((json.dumps(reply) + "\n").encode() * 2), True)

    def test_empty_and_oversize_briefs(self):
        for value in (b"   ", b"\0", b"\xef\xbb\xbf\n", b"\xff", b"x" * 16385):
            with patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(value))), self.assertRaises(c.Stop):
                c.main(["review", *self.live])
        self.cli.assert_not_called()


class LocatePathTests(unittest.TestCase):
    """Run unmodified scripts with an isolated search path and inert candidates."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="locate path ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.client = "agy.exe" if os.name == "nt" else "agy"
        self.home_bin = self.root / ".local" / "bin"
        self.local_bin = self.root / "agy" / "bin"

    def plant(self, directory):
        directory.mkdir(parents=True, exist_ok=True)
        file = directory / self.client
        file.write_bytes(b"placeholder")
        file.chmod(0o700)
        return file

    def locate(self, path, *args, expected=None):
        keys = ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATHEXT")
        env = {key: os.environ[key] for key in keys if key in os.environ}
        env.update(dict.fromkeys(("HOME", "USERPROFILE", "LOCALAPPDATA", "TEMP", "TMP"), str(self.root)))
        if path is not None:
            env["PATH"] = str(path)
        proc = subprocess.run([sys.executable, "-I", "-B", c.__file__, "locate", *args],
                              cwd=self.project, env=env, capture_output=True, timeout=15)
        self.assertEqual(proc.stderr, b"")
        self.assertEqual(proc.returncode, 2 if expected is None else 0)
        if expected is None:
            data = json.loads(proc.stdout)
            self.assertEqual(set(data), {"status", "web_prompt"})
            self.assertEqual(data["status"], "NOT_FOUND")
            self.assertIn("预期输出", data["web_prompt"])
            self.assertNotIn(str(self.root), data["web_prompt"])
        else:
            self.assertEqual(json.loads(proc.stdout), {
                "status": "CANDIDATE", "path": str(expected),
                "sha256": hashlib.sha256(b"placeholder").hexdigest(),
            })

    def test_no_implicit_default_directories(self):
        home = self.plant(self.home_bin)
        self.plant(self.local_bin)
        self.locate(self.root)
        home.unlink()
        self.locate(self.root)  # Windows local application data alone.

    def test_no_implicit_search_with_empty_or_unset_path(self):
        self.plant(self.home_bin)
        for path in ("", None):
            with self.subTest(path=path):
                self.locate(path)

    def test_skip_relative_and_current_directory(self):
        self.plant(self.project / "relative")
        self.plant(self.project)
        self.locate(os.pathsep.join(("relative", str(self.project))))

    def test_skip_redirected_candidates(self):
        bin_dir = self.root / "links"
        bin_dir.mkdir()
        target = self.plant(self.root / "outside")
        try:
            (bin_dir / self.client).symlink_to(target)
            (self.root / "redirect").symlink_to(target.parent, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        self.locate(os.pathsep.join((str(bin_dir), str(self.root / "redirect"))))

    def test_client_in_explicit_path_directory(self):
        self.locate(self.home_bin, expected=self.plant(self.home_bin))

    def test_explicit_approved_absolute_path_still_works(self):
        explicit = self.plant(self.root / "outside")
        self.locate("", "--agy", str(explicit), expected=explicit)


if __name__ == "__main__":
    unittest.main()
