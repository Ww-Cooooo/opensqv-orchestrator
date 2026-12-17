"""Exercise the public command line, including negative controls."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "skills" / "opensqv-orchestrator" / "scripts" / "review_set.py"


class ReviewSetTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="review set ")
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        self.snap = self.work / "review.json"
        self.source = self.work / "颜色 v1.py"
        self.source.write_text("raise RuntimeError('must not run')", encoding="utf-8")
        (self.work / "cases.txt").write_bytes(b"test\n")
        self.files = ["source=" + str(self.source), "cases=cases.txt"]

    def invoke(self, action, *items, code=0):
        proc = subprocess.run(
            [sys.executable, "-B", str(TOOL), action, self.snap.name, *items],
            cwd=self.work, capture_output=True, timeout=10,
        )
        self.assertEqual(code, proc.returncode, proc.stderr)
        self.assertEqual(b"", proc.stderr)
        return json.loads(proc.stdout)

    def freeze(self):
        self.assertEqual(self.invoke("freeze", *self.files)["status"], "RECORDED")

    def test_aliases_only_and_order_independent(self):
        self.freeze()
        data = json.loads(self.snap.read_bytes())
        self.assertEqual(set(data), {"format", "sha256"})
        self.assertEqual(set(data["sha256"]), {"source", "cases"})
        self.assertNotIn(b"RuntimeError", self.snap.read_bytes())
        self.assertNotIn(b".py", self.snap.read_bytes())
        self.assertEqual(self.invoke("check", *reversed(self.files))["status"], "MATCH")

    def test_code_drift_and_restoration(self):
        self.freeze()
        original = self.source.read_bytes()
        self.source.write_bytes(original + b"\n")
        delta = self.invoke("check", *self.files, code=1)
        self.assertEqual(delta["status"], "DIFFERENT")
        self.assertEqual(delta["changed"], ["source"])
        self.source.write_bytes(original)
        self.assertEqual(self.invoke("check", *self.files)["status"], "MATCH")

    def test_test_file_drift(self):
        self.freeze()
        (self.work / "cases.txt").write_bytes(b"")
        self.assertEqual(self.invoke("check", *self.files, code=1)["changed"], ["cases"])

    def test_scope_change(self):
        self.freeze()
        delta = self.invoke("check", self.files[0], "other=cases.txt", code=1)
        self.assertEqual(delta["added"], ["other"])
        self.assertEqual(delta["missing"], ["cases"])

    def test_no_overwrite(self):
        self.freeze()
        original = self.snap.read_bytes()
        self.source.write_bytes(b"new")
        self.assertEqual(self.invoke("freeze", *self.files, code=2)["status"], "ERROR")
        self.assertEqual(self.snap.read_bytes(), original)

    def test_missing_file_fails_closed(self):
        self.freeze()
        self.source.unlink()
        self.assertEqual(self.invoke("check", *self.files, code=2)["status"], "ERROR")

    def test_reject_bad_labels_and_directories(self):
        for item in ("cases=cases.txt", "/bad=cases.txt", "folder=.", "missing", "x="):
            with self.subTest(item=item):
                self.assertEqual(self.invoke("freeze", *self.files, item, code=2)["status"], "ERROR")
                self.assertFalse(self.snap.exists())

    def test_invalid_snapshot(self):
        self.freeze()
        valid = self.snap.read_text(encoding="utf-8")
        docs = ["{}", "null", "[", '{"format":"review-set/v1","sha256":{}}',
                valid.replace("review-set/v1", "other"),
                valid.replace('"format":', '"format":"other","format":'),
                valid.replace('"cases": "', '"cases": "g')]
        for text in docs:
            self.snap.write_text(text, encoding="utf-8")
            self.assertEqual(self.invoke("check", *self.files, code=2)["status"], "ERROR")

    def test_no_snapshot_written_by_check(self):
        self.assertEqual(self.invoke("check", *self.files, code=2)["status"], "ERROR")
        self.assertFalse(self.snap.exists())

    def test_unlisted_files_are_outside_scope(self):
        self.freeze()
        (self.work / "unlisted.txt").write_bytes(b"not tested")
        self.assertEqual(self.invoke("check", *self.files)["status"], "MATCH")

    def test_palette_counterexample(self):
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "examples" / "palette" / "check.py")],
            cwd=self.work, capture_output=True, timeout=10,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(b"Control failures: ['transparent']", proc.stdout)
        self.assertIn(b"Example failures: []", proc.stdout)


if __name__ == "__main__":
    unittest.main()
