"""Black-box tests for cleaning and read-only checks."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


TOOL = Path(__file__).with_name("notebook_clean.py").absolute()


def run(*args, data=b""):
    return subprocess.run(
        [sys.executable, str(TOOL), *args], input=data, capture_output=True, timeout=10
    )


def sample(**extra):
    cell = {
        "source": "print('星')",
        "cell_type": "code",
        "execution_count": None,
        "outputs": [],
        "metadata": {},
    }
    cell.update(extra)
    return json.dumps({"nbformat": 4, "cells": [cell]}).encode()


class CliTests(unittest.TestCase):
    def test_stdin_round_trip_with_bom(self):
        run1 = run("-", "--summary", data=b"\xef\xbb\xbf" + sample(outputs=[{"text": "private"}]))
        self.assertEqual(run1.returncode, 0)
        self.assertIn("星", run1.stdout.decode())
        self.assertNotIn(b"private", run1.stdout + run1.stderr)
        self.assertEqual(json.loads(run1.stderr)["outputs"], 1)
        self.assertEqual(run("-", data=run1.stdout).stdout, run1.stdout)
        self.assertEqual(run("-", "--check", data=run1.stdout).returncode, 0)

    def test_counts_and_timing_alone_are_dirty(self):
        for record in [sample(execution_count=0), sample(metadata={"execution": {}})]:
            result = run("--check", "--summary", "-", data=record)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(result.stdout)
            self.assertTrue(json.loads(result.stderr.splitlines()[-1])["changed"])

    def test_error_outweighs_dirty_and_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as folder:
            files = [Path(folder) / f"{i}.ipynb" for i in range(3)]
            docs = [sample(), b"not JSON", sample(outputs=[{"data": "do-not-print"}])]
            for path, doc in zip(files, docs):
                path.write_bytes(doc)
            result = run("--check", *files)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)
            self.assertIn(b"needs cleaning", result.stderr)
            self.assertNotIn(b"do-not-print", result.stderr)
            self.assertEqual([p.read_bytes() for p in files], docs)

    def test_no_overwrite_and_no_check_destination(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "test.ipynb"
            self.assertEqual(run("-", "-o", out, "--check", data=sample()).returncode, 2)
            self.assertFalse(out.exists())
            out.write_bytes(b"keep me")
            self.assertNotEqual(run("-", "-o", out, data=sample()).returncode, 0)
            self.assertEqual(out.read_bytes(), b"keep me")

    def test_invalid_json_does_not_silently_drop_fields(self):
        for data in [
            b'{"nbformat":4,"cells":[],"cells":[]}',
            b'{"nbformat":4,"cells":[],"extra":NaN}',
            b'{"nbformat":4,"cells":[],"extra":1e999}',
        ]:
            self.assertEqual(run("--check", "-", data=data).returncode, 2)
            self.assertFalse(run("-", data=data).stdout)

    def test_forbids_multiple_writes_or_stdin_reads(self):
        self.assertEqual(run("-", "-", "--check").returncode, 2)
        self.assertEqual(run("a", "b").returncode, 2)
