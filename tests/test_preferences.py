"""Exercise local preference commands, including negative controls."""
import errno
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "skills" / "opensqv-orchestrator" / "scripts" / "preferences.py"
ROUTES = ("host", "antigravity", "web", "local", "solo")
BUDGETS = ("included", "ask", "other")
SHARING = ("none", "brief", "review")
PROVIDERS = ("codex", "gemini", "claude", "grok", "deepseek", "local", "other")
MODELS = (
    "gemini-4-carbon-low",
    "gemini-4-carbon-medium",
    "gemini-4-carbon-high",
    "gemini-4-neon-low",
    "gemini-4-neon-medium",
    "gemini-4-neon-high",
    "gemini-4-neon-xhigh",
    "gemini-4-hydrogen-low",
    "gemini-4-hydrogen-medium",
    "gemini-4-hydrogen-high",
    "gemini-4-hydrogen-xhigh",
)
PLAIN_KEYS = ["status", "version", "route", "budget", "sharing", "providers"]
MODEL_KEYS = PLAIN_KEYS + ["model", "effort"]
STORE_KEYS = ["version", "route", "budget", "sharing", "providers"]
STORE_MODEL_KEYS = STORE_KEYS + ["model"]


def effort_of(model):
    for effort in ("xhigh", "medium", "high", "low"):
        if model.endswith("-" + effort):
            return effort
    raise AssertionError(model)


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="pref-")
        self.addCleanup(folder.cleanup)
        self.links = []
        self.addCleanup(self.remove_links)
        self.work = Path(folder.name)
        self.home = self.work / "home"
        self.left = self.work / "left"
        self.right = self.work / "right"
        self.home.mkdir()
        self.left.mkdir()
        self.right.mkdir()
        (self.left / "sub").mkdir()

    def remove_links(self):
        for path in reversed(self.links):
            try:
                if os.path.islink(path):
                    path.unlink()
                elif path.is_dir():
                    os.rmdir(path)
            except OSError:
                pass

    def child_env(self):
        env = os.environ.copy()
        home = str(self.home)
        drive, tail = os.path.splitdrive(home)
        env["HOME"] = home
        env["USERPROFILE"] = home
        env["HOMEDRIVE"] = drive
        env["HOMEPATH"] = tail or "\\"
        return env

    def invoke(self, *args, cwd=None, code=0):
        proc = subprocess.run(
            [sys.executable, "-B", str(TOOL), *args],
            cwd=str(cwd or self.left),
            env=self.child_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=10,
        )
        self.proc = proc
        self.assertEqual(code, proc.returncode, proc.stderr or proc.stdout)
        self.assertEqual(b"", proc.stderr)
        self.assertNotIn(b"\r", proc.stdout)
        loaded = json.loads(proc.stdout)
        rendered = json.dumps(
            loaded, ensure_ascii=True, separators=(",", ":")
        ).encode("ascii") + b"\n"
        self.assertEqual(rendered, proc.stdout)
        if code:
            self.assertEqual({"status": "ERROR"}, loaded)
            return loaded
        self.assertIn(loaded["status"], {"EMPTY", "SAVED", "FOUND", "CLEARED"})
        if loaded["status"] in {"SAVED", "FOUND"}:
            self.assertIn(loaded["route"], ROUTES)
            self.assertIn(loaded["budget"], BUDGETS)
            self.assertIn(loaded["sharing"], SHARING)
            self.assertIsInstance(loaded["providers"], list)
            self.assertEqual(list(dict.fromkeys(loaded["providers"])), loaded["providers"])
            for name in loaded["providers"]:
                self.assertIn(name, PROVIDERS)
            if "model" in loaded:
                self.assertEqual(MODEL_KEYS, list(loaded))
                self.assertEqual(2, loaded["version"])
                self.assertIn(loaded["model"], MODELS)
                self.assertEqual(effort_of(loaded["model"]), loaded["effort"])
                self.assertEqual("antigravity", loaded["route"])
                self.assertIn("gemini", loaded["providers"])
            else:
                self.assertEqual(PLAIN_KEYS, list(loaded))
                self.assertEqual(1, loaded["version"])
                self.assertNotIn("effort", loaded)
        else:
            self.assertEqual(["status"], list(loaded))
        self.assert_paths_absent(proc.stdout)
        self.assert_records_omit_paths()
        return loaded

    def digest(self, project):
        text = os.path.normcase(os.path.normpath(str(Path(project))))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def entries(self):
        folder = self.home / ".opensqv" / "preferences"
        if not folder.is_dir():
            return []
        return sorted(folder.iterdir(), key=lambda item: item.name)

    def stored(self, project=None):
        record = self.home / ".opensqv" / "preferences" / (
            self.digest(project or self.left) + ".json"
        )
        return json.loads(record.read_bytes()), record

    def assert_paths_absent(self, blob):
        for folder in (self.work, self.home, self.left, self.right):
            text = str(folder)
            samples = (text, os.path.normcase(text), text.replace("\\", "\\\\"))
            for sample in samples:
                self.assertNotIn(sample.encode(), blob)

    def assert_records_omit_paths(self):
        for record in self.entries():
            if not record.is_file() or os.path.islink(record):
                continue
            blob = record.read_bytes()
            self.assertFalse(blob.startswith(b"\xef\xbb\xbf"))
            self.assertNotIn(b"\r", blob)
            self.assert_paths_absent(blob)

    def make_link(self, target, link):
        try:
            os.symlink(
                os.fspath(target), os.fspath(link), target_is_directory=target.is_dir()
            )
        except OSError as exc:
            denied = exc.errno in {errno.EPERM, errno.EACCES}
            if denied or getattr(exc, "winerror", None) in {5, 1314}:
                self.skipTest("link unavailable")
            raise
        self.links.append(link)

    def make_junction(self, link, target):
        env = os.environ.copy()
        env["LINK"] = str(link)
        env["TARGET"] = str(target)
        try:
            proc = subprocess.run(
                [
                    "pwsh", "-NoProfile", "-Command",
                    "New-Item -ItemType Junction -Path $env:LINK -Target $env:TARGET | Out-Null",
                ],
                env=env, capture_output=True, timeout=10,
            )
        except OSError:
            self.skipTest("link unavailable")
            return
        if proc.returncode != 0 or not link.exists():
            self.skipTest("link unavailable")
        self.links.append(link)

    def remember_neon(self, **extra):
        args = [
            "set", "--route", "antigravity", "--provider", "gemini",
            "--model", "gemini-4-neon-medium", "--budget", "included",
            "--sharing", "review",
        ]
        for key, value in extra.items():
            flag = "--" + key
            if flag in args:
                args[args.index(flag) + 1] = value
            else:
                args.extend([flag, value])
        return self.invoke(*args)

    def test_missing_storage_has_no_side_effects(self):
        self.invoke(code=2)
        self.assertEqual("EMPTY", self.invoke("show")["status"])
        self.assertEqual("EMPTY", self.invoke("clear")["status"])
        self.assertFalse((self.home / ".opensqv").exists())

    def test_defaults_roundtrip_and_file_shape(self):
        saved = self.invoke("set", "--route", "host")
        self.assertEqual("SAVED", saved["status"])
        self.assertEqual("included", saved["budget"])
        self.assertEqual("none", saved["sharing"])
        self.assertEqual([], saved["providers"])
        record = self.entries()[0]
        self.assertEqual([self.digest(self.left) + ".json"], [record.name])
        self.assertRegex(record.name, r"^[0-9a-f]{64}\.json$")
        stored = json.loads(record.read_bytes())
        self.assertEqual(STORE_KEYS, list(stored))
        self.assertNotIn("status", stored)
        shown = self.invoke("show")
        self.assertEqual("FOUND", shown.pop("status"))
        self.assertEqual(stored, shown)
        for route in ROUTES:
            self.assertEqual(route, self.invoke("set", "--route", route)["route"])
            self.assertEqual(route, self.invoke("show")["route"])
        for budget in BUDGETS:
            self.invoke("set", "--route", "host", "--budget", budget)
            self.assertEqual(budget, self.invoke("show")["budget"])
        for sharing in SHARING:
            self.invoke("set", "--route", "host", "--sharing", sharing)
            self.assertEqual(sharing, self.invoke("show")["sharing"])
        chosen = self.invoke(
            "set", "--route=antigravity", "--budget=ask", "--sharing=brief",
            "--provider=codex", "--provider=gemini", "--provider=claude",
            "--provider=grok", "--provider=deepseek", "--provider=local",
            "--provider=other",
        )
        self.assertEqual(list(PROVIDERS), chosen["providers"])
        self.assertEqual([record.name], [item.name for item in self.entries()])
        self.assertFalse(any(item.suffix == ".part" for item in self.entries()))

    def test_projects_are_independent(self):
        self.invoke(
            "set", "--route", "host", "--budget", "ask", "--sharing", "brief",
            "--provider", "grok", "--provider", "claude",
        )
        self.invoke(
            "set", "--project", str(self.right), "--route", "local",
            "--sharing", "review", "--provider", "gemini",
        )
        left = self.invoke("show")
        right = self.invoke("show", cwd=self.right)
        self.assertEqual("host", left["route"])
        self.assertEqual("ask", left["budget"])
        self.assertEqual("brief", left["sharing"])
        self.assertEqual(["grok", "claude"], left["providers"])
        self.assertEqual("local", right["route"])
        self.assertEqual("included", right["budget"])
        self.assertEqual("review", right["sharing"])
        self.assertEqual(["gemini"], right["providers"])
        self.assertEqual("EMPTY", self.invoke("show", cwd=self.work)["status"])
        self.assertEqual(
            {self.digest(self.left) + ".json", self.digest(self.right) + ".json"},
            {item.name for item in self.entries()},
        )

    def test_set_replaces_whole_record(self):
        self.invoke("set", "--route", "host", "--provider", "grok", "--budget", "ask")
        replaced = self.invoke(
            "set", "--route", "solo", "--budget", "other",
            "--sharing", "brief", "--provider", "local",
        )
        self.assertEqual("solo", replaced["route"])
        self.assertEqual(["local"], replaced["providers"])
        found = self.invoke("show")
        self.assertEqual("other", found["budget"])
        self.assertEqual("brief", found["sharing"])
        self.assertEqual(["local"], found["providers"])
        self.assertEqual(1, len(self.entries()))

    def test_clear_removes_only_own_record(self):
        self.invoke("set", "--route", "host")
        self.invoke("set", "--route", "web", cwd=self.right)
        stray = self.home / ".opensqv" / "preferences" / "keep.json"
        stray.write_bytes(b"{}\n")
        self.assertEqual("CLEARED", self.invoke("clear")["status"])
        self.assertEqual("EMPTY", self.invoke("show")["status"])
        self.assertEqual("EMPTY", self.invoke("clear")["status"])
        left = self.home / ".opensqv" / "preferences" / (self.digest(self.left) + ".json")
        self.assertFalse(left.exists())
        self.assertEqual(b"{}\n", stray.read_bytes())
        self.assertEqual("web", self.invoke("show", cwd=self.right)["route"])
        self.assertTrue((self.home / ".opensqv" / "preferences").is_dir())
        self.invoke("clear", cwd=self.right)
        self.assertTrue((self.home / ".opensqv" / "preferences").is_dir())
        self.assertEqual(["keep.json"], [item.name for item in self.entries()])

    def test_spellings_share_one_index(self):
        self.invoke("set", "--route", "solo", "--provider", "other")
        self.invoke("show", "--project", str(self.left / "."))
        self.invoke("show", "--project", str(self.left / "sub" / ".."))
        self.invoke("show", "--project", "left", cwd=self.work)
        if os.name == "nt":
            self.invoke("show", "--project", str(self.left).upper())
        self.invoke("set", "--route", "web", "--project", os.path.join("..", "right"))
        self.assertEqual("web", self.invoke("show", cwd=self.right)["route"])
        self.assertEqual("solo", self.invoke("show")["route"])
        self.assertEqual(
            {self.digest(self.left) + ".json", self.digest(self.right) + ".json"},
            {item.name for item in self.entries()},
        )

    def test_invalid_values_do_not_write(self):
        missing = self.work / "missing"
        notes = self.work / "notes.txt"
        notes.write_bytes(b"abc")
        samples = [
            ["set"],
            ["set", "--budget", "included"],
            ["set", "--route", "cloud"],
            ["set", "--route", "other"],
            ["set", "--route", "Host"],
            ["set", "--route", "host", "--budget", "free"],
            ["set", "--route", "host", "--sharing", "full"],
            ["set", "--route", "host", "--sharing", "None"],
            ["set", "--route", "host", "--provider", "gpt"],
            ["set", "--route", "host", "--provider", ""],
            ["set", "--route", "host", "--provider", "grok", "--provider", "grok"],
            ["set", "--route", "host", "--route", "web"],
            ["set", "--route", "host", "--budget", "ask", "--budget", "other"],
            ["set", "--route", "host", "--sharing", "none", "--sharing", "brief"],
            ["set", "--route", "host", "--pro", "grok"],
            ["set", "--route", "host", "--provider"],
            ["show", "--route", "host"],
            ["clear", "--sharing", "none"],
            ["move"],
            ["show", "extra"],
            ["show", "--project"],
            ["show", "--project", ""],
            ["show", "--project="],
            ["show", "--project", str(missing)],
            ["show", "--project", str(notes)],
            ["clear", "--project", str(notes)],
            ["set", "--project", str(notes), "--route", "host"],
            ["show", "--help"],
            ["set", "--route", "host", "--unknown", "1"],
            ["set", "--route", "antigravity", "--provider", "gemini",
             "--model", "gemini-4-neon"],
            ["set", "--route", "antigravity", "--provider", "gemini",
             "--model", "gemini-4-neon-medium-extra"],
            ["set", "--route", "antigravity", "--provider", "gemini",
             "--model", "Gemini-4-neon-medium"],
            ["set", "--route", "antigravity", "--provider", "gemini",
             "--model", "gemini-2.5-pro"],
            ["set", "--route", "antigravity", "--provider", "gemini",
             "--model", "claude-opus-5-5-high"],
            ["set", "--route", "antigravity", "--provider", "gemini",
             "--model", "neon medium"],
            ["set", "--route", "antigravity", "--provider", "gemini",
             "--model", ""],
            ["set", "--route", "web", "--provider", "gemini",
             "--model", "gemini-4-neon-medium"],
            ["set", "--route", "host", "--provider", "gemini",
             "--model", "gemini-4-neon-medium"],
            ["set", "--route", "antigravity", "--provider", "claude",
             "--model", "gemini-4-neon-medium"],
            ["set", "--route", "antigravity",
             "--model", "gemini-4-neon-medium"],
            ["set", "--route", "antigravity", "--provider", "gemini",
             "--model", "gemini-4-neon-medium", "--model", "gemini-4-carbon-high"],
            ["set", "--route", "antigravity", "--provider", "gemini",
             "--effort", "medium"],
            ["show", "--model", "gemini-4-neon-medium"],
        ]
        for sample in samples:
            with self.subTest(sample=sample):
                self.invoke(*sample, code=2)
                self.assertFalse((self.home / ".opensqv").exists())

    def test_rejected_update_keeps_record(self):
        self.invoke("set", "--route", "host", "--provider", "claude")
        before = self.entries()[0].read_bytes()
        self.invoke("set", "--route", "nope", code=2)
        self.invoke("show", "--provider", "grok", code=2)
        self.assertEqual(before, self.entries()[0].read_bytes())
        self.assertEqual(["claude"], self.invoke("show")["providers"])

    def test_conflicting_projects_never_clear_or_overwrite(self):
        self.invoke("set", "--route", "web", cwd=self.right)
        projects = ["--project", str(self.left), "--project", str(self.right)]
        self.invoke("clear", *projects, code=2)
        self.invoke("set", "--route", "solo", *projects, code=2)
        self.assertEqual("web", self.invoke("show", cwd=self.right)["route"])
        self.assertEqual("EMPTY", self.invoke("show")["status"])

    def test_show_does_not_rewrite(self):
        self.invoke("set", "--route", "host", "--provider", "deepseek")
        record = self.entries()[0]
        pretty = (
            b'{\n  "providers": ["deepseek"],\n  "sharing": "none",\n'
            b'  "budget": "included",\n  "route": "host",\n  "version": 1\n}\n'
        )
        record.write_bytes(pretty)
        found = self.invoke("show")
        self.assertEqual("FOUND", found["status"])
        self.assertEqual(["deepseek"], found["providers"])
        self.assertEqual(pretty, record.read_bytes())

    def test_corrupt_records_fail_closed(self):
        self.invoke("set", "--route", "host", "--provider", "grok")
        record = self.entries()[0]
        valid = record.read_bytes()
        marker = b"zz-bad-value"
        samples = [
            b"",
            b"{}",
            b"null",
            b"[]",
            b"{",
            b"{}\n{}",
            b'{"version":1}',
            b'{"version":"1","route":"host","budget":"included","sharing":"none","providers":[]}\n',
            b'{"version":2,"route":"host","budget":"included","sharing":"none","providers":[]}\n',
            b'{"version":0,"route":"host","budget":"included","sharing":"none","providers":[]}\n',
            b'{"version":true,"route":"host","budget":"included","sharing":"none","providers":[]}\n',
            b'{"version":1,"route":"host","budget":"included","sharing":"none","providers":[],"note":"zz-bad-value"}\n',
            b'{"version":1,"version":1,"route":"host","budget":"included","sharing":"none","providers":[]}\n',
            b'{"version":1,"route":"nope","budget":"included","sharing":"none","providers":[]}\n',
            b'{"version":1,"route":"host","budget":"included","sharing":"none","providers":["grok","grok"]}\n',
            b'{"version":1,"route":"host","budget":"included","sharing":"none","providers":"grok"}\n',
            b'{"version":1,"route":"host","budget":"included","sharing":"none","providers":[1]}\n',
            b'{"version":1,"route":"antigravity","budget":"included","sharing":"none","providers":["gemini"],"model":"gemini-4-neon-medium"}\n',
            b'{"version":2,"route":"antigravity","budget":"included","sharing":"review","providers":["gemini"]}\n',
            b'{"version":2,"route":"antigravity","budget":"included","sharing":"review","providers":["gemini"],"model":"gemini-4-neon-medium","effort":"medium"}\n',
            b'{"version":2,"route":"web","budget":"included","sharing":"review","providers":["gemini"],"model":"gemini-4-neon-medium"}\n',
            b'{"version":2,"route":"antigravity","budget":"included","sharing":"review","providers":["gemini"],"model":null}\n',
            b'{"version":2,"route":"antigravity","budget":"included","sharing":"review","providers":["gemini"],"model":"zz-bad-value"}\n',
            b"\xef\xbb\xbf" + valid,
            b"\xff\xfe",
            b"x" * 5000,
        ]
        for sample in samples:
            with self.subTest(sample=sample[:48]):
                record.write_bytes(sample)
                self.invoke("show", code=2)
                self.assertEqual(sample, record.read_bytes())
                self.assertNotIn(marker, self.proc.stdout)
                self.assertNotIn(marker, self.proc.stderr)
        self.invoke("set", "--route", "web", "--budget", "ask")
        self.assertEqual("web", self.invoke("show")["route"])
        self.assertEqual("ask", self.invoke("show")["budget"])

    def test_clear_bad_record_without_echo(self):
        self.invoke("set", "--route", "host")
        record = self.entries()[0]
        record.write_bytes(b'{"note":"zz-bad-value"}\n')
        self.assertEqual("CLEARED", self.invoke("clear")["status"])
        self.assertFalse(record.exists())
        self.assertNotIn(b"zz-bad-value", self.proc.stdout)
        self.assertEqual("EMPTY", self.invoke("show")["status"])

    def test_directory_record_is_left_in_place(self):
        self.invoke("set", "--route", "host")
        record = self.entries()[0]
        record.unlink()
        record.mkdir()
        self.invoke("show", code=2)
        self.invoke("clear", code=2)
        self.invoke("set", "--route", "web", code=2)
        self.assertTrue(record.is_dir())
        self.assertEqual([], list(record.iterdir()))

    def test_storage_file_is_not_followed(self):
        root = self.home / ".opensqv"
        root.mkdir()
        blocked = root / "preferences"
        blocked.write_bytes(b"zz-bad-value\n")
        self.invoke("show", code=2)
        self.invoke("clear", code=2)
        self.invoke("set", "--route", "host", code=2)
        self.assertEqual(b"zz-bad-value\n", blocked.read_bytes())

    def test_storage_redirect_is_refused(self):
        outside = self.work / "outside"
        outside.mkdir()
        root = self.home / ".opensqv"
        self.make_link(outside, root)
        self.invoke("show", code=2)
        self.invoke("clear", code=2)
        self.invoke("set", "--route", "host", code=2)
        self.assertEqual([], list(outside.iterdir()))
        root.unlink()
        self.links.remove(root)
        root.mkdir()
        nested = root / "preferences"
        self.make_link(outside, nested)
        self.invoke("set", "--route", "host", code=2)
        self.assertEqual([], list(outside.iterdir()))

    def test_symlink_project_is_refused(self):
        outside = self.work / "outside"
        outside.mkdir()
        link = self.work / "jump-link"
        self.make_link(outside, link)
        self.invoke("set", "--project", str(link), "--route", "host", code=2)
        self.invoke("show", "--project", str(link), code=2)
        self.invoke("clear", "--project", str(link), code=2)
        self.assertEqual([], list(outside.iterdir()))
        self.assertFalse((self.home / ".opensqv").exists())

    def test_junction_project_is_refused(self):
        if os.name != "nt":
            self.skipTest("junctions are not used here")
        outside = self.work / "outside"
        outside.mkdir()
        link = self.work / "jump-junction"
        self.make_junction(link, outside)
        self.invoke("set", "--project", str(link), "--route", "host", code=2)
        self.invoke("show", "--project", str(link), code=2)
        self.invoke("clear", "--project", str(link), code=2)
        self.assertEqual([], list(outside.iterdir()))
        self.assertFalse((self.home / ".opensqv").exists())

    def test_record_symlink_is_not_followed(self):
        self.invoke("set", "--route", "host", "--provider", "grok")
        record = self.entries()[0]
        note = self.work / "note.txt"
        note.write_bytes(b"zz-outside-note\n")
        record.unlink()
        self.make_link(note, record)
        self.invoke("show", code=2)
        self.invoke("set", "--route", "web", code=2)
        self.invoke("clear", code=2)
        self.assertEqual(b"zz-outside-note\n", note.read_bytes())
        self.assertTrue(os.path.islink(record))
        self.assertFalse(any(item.name.endswith(".part") for item in self.entries()))
        self.assertNotIn(b"zz-outside-note", self.proc.stdout)

    def test_model_roundtrip_across_processes(self):
        saved = self.invoke(
            "set", "--route", "antigravity", "--provider", "gemini",
            "--model", "gemini-4-neon-medium",
        )
        self.assertEqual("SAVED", saved["status"])
        self.assertEqual("gemini-4-neon-medium", saved["model"])
        self.assertEqual("medium", saved["effort"])
        stored, record = self.stored()
        self.assertEqual(STORE_MODEL_KEYS, list(stored))
        self.assertEqual(2, stored["version"])
        self.assertEqual("gemini-4-neon-medium", stored["model"])
        self.assertNotIn("effort", stored)
        self.assertNotIn("status", stored)
        shown = self.invoke("show")
        self.assertEqual("FOUND", shown["status"])
        self.assertEqual("gemini-4-neon-medium", shown["model"])
        self.assertEqual("medium", shown["effort"])
        again = self.invoke("show")
        self.assertEqual(shown, again)
        self.assertEqual(stored, json.loads(record.read_bytes()))

    def test_known_models_keep_effort_suffix(self):
        for model in MODELS:
            with self.subTest(model=model):
                saved = self.invoke(
                    "set", "--route", "antigravity", "--provider", "gemini",
                    "--model", model,
                )
                self.assertEqual(model, saved["model"])
                self.assertEqual(effort_of(model), saved["effort"])
                shown = self.invoke("show")
                self.assertEqual(model, shown["model"])
                self.assertEqual(effort_of(model), shown["effort"])
        xhigh = self.invoke(
            "set", "--route", "antigravity", "--provider", "gemini",
            "--model", "gemini-4-neon-xhigh",
        )
        self.assertEqual("xhigh", xhigh["effort"])
        self.assertNotEqual("high", xhigh["effort"])

    def test_old_record_is_read_without_upgrade_or_guess(self):
        folder = self.home / ".opensqv" / "preferences"
        folder.mkdir(parents=True)
        record = folder / (self.digest(self.left) + ".json")
        raw = (
            b'{"version":1,"route":"antigravity","budget":"included",'
            b'"sharing":"review","providers":["gemini"]}\n'
        )
        record.write_bytes(raw)
        found = self.invoke("show")
        self.assertEqual("FOUND", found["status"])
        self.assertEqual(1, found["version"])
        self.assertEqual("antigravity", found["route"])
        self.assertEqual(["gemini"], found["providers"])
        self.assertNotIn("model", found)
        self.assertNotIn("effort", found)
        self.assertEqual(raw, record.read_bytes())
        rewritten = self.invoke(
            "set", "--route", "antigravity", "--provider", "gemini",
            "--budget", "included", "--sharing", "review",
        )
        self.assertEqual(1, rewritten["version"])
        self.assertNotIn("model", rewritten)
        stored, path = self.stored()
        self.assertEqual(STORE_KEYS, list(stored))
        self.assertEqual(1, stored["version"])
        self.assertEqual(raw, path.read_bytes())

    def test_budget_and_sharing_keep_applicable_model(self):
        self.remember_neon()
        budget = self.invoke(
            "set", "--route", "antigravity", "--provider", "gemini",
            "--budget", "ask", "--sharing", "review",
        )
        self.assertEqual("ask", budget["budget"])
        self.assertEqual("gemini-4-neon-medium", budget["model"])
        self.assertEqual("medium", budget["effort"])
        sharing = self.invoke(
            "set", "--route", "antigravity", "--provider", "gemini",
            "--budget", "ask", "--sharing", "brief",
        )
        self.assertEqual("brief", sharing["sharing"])
        self.assertEqual("gemini-4-neon-medium", sharing["model"])
        stored, _record = self.stored()
        self.assertEqual("gemini-4-neon-medium", stored["model"])
        self.assertEqual(2, stored["version"])

    def test_web_person_and_explicit_removal_drop_model(self):
        self.remember_neon()
        web = self.invoke(
            "set", "--route", "web", "--provider", "gemini",
            "--budget", "included", "--sharing", "review",
        )
        self.assertEqual("web", web["route"])
        self.assertEqual(["gemini"], web["providers"])
        self.assertNotIn("model", web)
        stored, _record = self.stored()
        self.assertEqual(STORE_KEYS, list(stored))
        self.assertEqual(1, stored["version"])
        self.remember_neon()
        switched = self.invoke(
            "set", "--route", "antigravity", "--provider", "claude",
            "--budget", "included", "--sharing", "review",
        )
        self.assertEqual(["claude"], switched["providers"])
        self.assertNotIn("model", switched)
        stored, _record = self.stored()
        self.assertNotIn("model", stored)
        self.remember_neon()
        cleared = self.invoke(
            "set", "--route", "antigravity", "--provider", "gemini",
            "--model", "none", "--budget", "included", "--sharing", "review",
        )
        self.assertEqual(["gemini"], cleared["providers"])
        self.assertNotIn("model", cleared)
        shown = self.invoke("show")
        self.assertNotIn("model", shown)
        stored, _record = self.stored()
        self.assertEqual(STORE_KEYS, list(stored))
        self.assertNotIn(b"gemini-4-neon-medium", self.entries()[0].read_bytes())
        self.assertNotIn(b"medium", self.entries()[0].read_bytes())

    def test_model_can_be_changed(self):
        self.remember_neon()
        changed = self.invoke(
            "set", "--route", "antigravity", "--provider", "gemini",
            "--model", "gemini-4-carbon-high", "--budget", "included",
            "--sharing", "review",
        )
        self.assertEqual("gemini-4-carbon-high", changed["model"])
        self.assertEqual("high", changed["effort"])
        shown = self.invoke("show")
        self.assertEqual("gemini-4-carbon-high", shown["model"])
        self.assertNotEqual("gemini-4-neon-medium", shown["model"])

    def test_model_projects_stay_apart_and_clear(self):
        self.remember_neon()
        self.invoke(
            "set", "--project", str(self.right), "--route", "antigravity",
            "--provider", "gemini", "--model", "gemini-4-hydrogen-xhigh",
        )
        left = self.invoke("show")
        right = self.invoke("show", cwd=self.right)
        self.assertEqual("gemini-4-neon-medium", left["model"])
        self.assertEqual("medium", left["effort"])
        self.assertEqual("gemini-4-hydrogen-xhigh", right["model"])
        self.assertEqual("xhigh", right["effort"])
        self.assertEqual("EMPTY", self.invoke("show", cwd=self.work)["status"])
        self.assertEqual("CLEARED", self.invoke("clear")["status"])
        self.assertEqual("EMPTY", self.invoke("show")["status"])
        kept = self.invoke("show", cwd=self.right)
        self.assertEqual("gemini-4-hydrogen-xhigh", kept["model"])
        self.invoke("clear", cwd=self.right)
        self.assertEqual("EMPTY", self.invoke("show", cwd=self.right)["status"])

    def test_rejected_model_update_keeps_saved_model(self):
        self.remember_neon()
        before = self.entries()[0].read_bytes()
        self.invoke(
            "set", "--route", "web", "--provider", "gemini",
            "--model", "gemini-4-neon-medium", code=2,
        )
        self.invoke(
            "set", "--route", "antigravity", "--provider", "gemini",
            "--model", "gemini-4-neon", code=2,
        )
        self.assertEqual(before, self.entries()[0].read_bytes())
        shown = self.invoke("show")
        self.assertEqual("gemini-4-neon-medium", shown["model"])
        self.assertEqual("medium", shown["effort"])

    def test_show_does_not_rewrite_model_record(self):
        self.remember_neon()
        stored, record = self.stored()
        pretty = (
            b'{\n  "model": "gemini-4-neon-medium",\n  "providers": ["gemini"],\n'
            b'  "sharing": "review",\n  "budget": "included",\n'
            b'  "route": "antigravity",\n  "version": 2\n}\n'
        )
        record.write_bytes(pretty)
        found = self.invoke("show")
        self.assertEqual("gemini-4-neon-medium", found["model"])
        self.assertEqual("medium", found["effort"])
        self.assertEqual(pretty, record.read_bytes())
        self.assertEqual(stored["model"], found["model"])

    def test_sources_are_plain_utf8(self):
        pieces = (
            ("sec", "ret"),
            ("pass", "word"),
            ("tok", "en"),
            ("api", "_key"),
            ("creden", "tial"),
        )
        for path in (TOOL, Path(__file__)):
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(bytes((239, 187, 191))))
            self.assertNotIn(b"\r", raw)
            text = raw.decode("utf-8")
            self.assertNotIn(chr(123) * 2, text)
            self.assertNotIn(":" + ("/" * 2), text)
            self.assertIsNone(re.search(r"[A-Za-z]:\\", text))
            folded = text.lower()
            for left, right in pieces:
                self.assertNotIn(left + right, folded)


if __name__ == "__main__":
    unittest.main()
