"""Run the downloadable program outside this checkout with isolated imports."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import build_zipapp

ROOT = Path(__file__).resolve().parent
BUILDER = ROOT / "build_zipapp.py"


class AppTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.app = self.folder / "notebook clean.pyz"
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        self.env.update(
            GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1"
        )
        self.invoke(BUILDER, "--out", self.app)

    def invoke(self, target, *args, status=0, data=b""):
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(target), *args],
            cwd=self.folder,
            input=data,
            capture_output=True,
            timeout=20,
            env=self.env,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def test_recipe_is_repeatable_and_excludes_local_files(self):
        self.assertEqual(build_zipapp.build(), self.app.read_bytes())
        self.invoke(BUILDER, "--check", self.app)
        with zipfile.ZipFile(self.app) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(
                z.namelist(),
                [
                    "__main__.py",
                    "notebook_clean.py",
                    "staged_notebooks.py",
                    "LICENSE",
                    "examples/staged.ipynb",
                    "examples/working.ipynb",
                    "examples/clean.ipynb",
                    "examples/wrong-clean.ipynb",
                ],
            )
            for item in z.infolist():
                self.assertEqual(item.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(item.compress_type, zipfile.ZIP_STORED)
        before = self.app.read_bytes()[:-1] + b"X"
        self.app.write_bytes(before)
        self.invoke(BUILDER, "--check", self.app, status=1)
        self.invoke(BUILDER, "--out", self.app, status=2)
        self.assertEqual(self.app.read_bytes(), before)
        self.invoke(BUILDER, "--out", "mistake.ipynb", status=2)
        self.assertFalse((self.folder / "mistake.ipynb").exists())

    def test_file_mode_preserves_bytes_and_exit_codes(self):
        dirty = (ROOT / "examples/staged.ipynb").read_bytes()
        expected = (ROOT / "examples/clean.ipynb").read_bytes()
        result = self.invoke(self.app, "clean", "--preserve", "-", data=dirty)
        self.assertEqual(result.stdout, expected)
        self.invoke(self.app, "clean", "--check", "--preserve", "-", data=dirty, status=1)
        self.invoke(self.app, "clean", "--check", "--preserve", "-", data=expected)
        self.invoke(self.app, "clean", "--check", "-", data=b"bad", status=2)
        self.invoke(self.app, "--help")
        self.invoke(self.app, "stage", "--help")
        self.invoke(self.app, "clean", "--help")
        self.invoke(self.app, "demo", "unexpected", status=2)
        self.invoke(self.app, status=2)

    @unittest.skipUnless(shutil.which("git"), "Git is required")
    def test_demo_ignores_caller_index_and_reports_both_languages(self):
        index = self.folder / "other.idx"
        index.write_bytes(b"caller index sentinel")
        self.env.update(GIT_INDEX_FILE=str(index), GIT_DIR=str(self.folder / "not a Git dir"))
        for args in [(), ("--zh",)]:
            text = self.invoke(self.app, "demo", *args).stdout.decode("utf-8")
            for clue in ("1,369", "gain = 2", "gain = 3", "暂存" if args else "index"):
                self.assertIn(clue, text)
            self.assertEqual(index.read_bytes(), b"caller index sentinel")
            self.assertEqual(set(self.folder.iterdir()), {index, self.app})

    @unittest.skipUnless(shutil.which("git"), "Git is required")
    def test_zipapp_runs_the_full_review_from_a_fresh_directory(self):
        repo = self.folder / "checkout"
        repo.mkdir()

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=repo, env=self.env, timeout=10)

        git("init", "-q", "--template=")
        git("config", "core.autocrlf", "false")
        self.folder = repo
        review = repo.parent / "review"
        path = repo / "PRIVATE.ipynb"
        original = (ROOT / "examples/staged.ipynb").read_bytes()
        local = (ROOT / "examples/working.ipynb").read_bytes()
        path.write_bytes(original)
        git("add", "--", path.name)
        self.invoke(self.app, "stage", "--save-review", review)
        path.write_bytes(local)
        self.invoke(self.app, "stage", "--check-review", review)
        git("add", "--", path.name)
        self.invoke(self.app, "stage", "--apply-reviewed", review, status=2)
        self.assertEqual(git("show", ":PRIVATE.ipynb"), local)
        path.write_bytes(original)
        git("add", "--", path.name)
        path.write_bytes(local)
        out = self.invoke(self.app, "stage", "--apply-reviewed", review, "--json")
        self.assertNotIn(b"PRIVATE", out.stdout)
        self.assertEqual(json.loads(out.stdout)["outputs"], 2)
        self.assertEqual(
            git("show", ":PRIVATE.ipynb"), (ROOT / "examples/clean.ipynb").read_bytes()
        )
        self.assertEqual(path.read_bytes(), local)
        self.invoke(self.app, "stage", "--check")
