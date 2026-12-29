"""Verify the examples without writing into the checkout, or running notebook cells."""

from decimal import Decimal
import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples"


class ExampleTests(unittest.TestCase):
    def test_checked_in_notebooks_reproduce_exactly(self):
        with patch.object(sys, "path", list(sys.path)):
            examples = runpy.run_path(str(EXAMPLES / "create.py"))["examples"]()
        self.assertEqual(
            set(examples),
            {"staged.ipynb", "working.ipynb", "clean.ipynb", "wrong-clean.ipynb"},
        )
        for name, data in examples.items():
            self.assertEqual((EXAMPLES / name).read_bytes(), data, name)
            notebook = json.loads(data, parse_float=Decimal)
            self.assertEqual(notebook["metadata"]["calibration"], Decimal("0.1234567890123456789"))
            self.assertIn("readings.svg", notebook["cells"][0]["attachments"])
            self.assertEqual(len(notebook["cells"]), 4)

    def test_two_equal_sized_clean_results_differ_only_in_gain(self):
        def run(name):
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(ROOT / "notebook_clean.py"),
                    "--preserve",
                    "--summary",
                    str(EXAMPLES / name),
                ],
                check=True,
                capture_output=True,
                timeout=20,
            )
            stats = json.loads(result.stderr)
            self.assertEqual((stats["outputs"], stats["changed_cells"]), (2, 3))
            self.assertTrue(stats["widget_state"])
            self.assertEqual(stats["after_bytes"], len(result.stdout))
            return result.stdout

        staged = run("staged.ipynb")
        working = run("working.ipynb")
        self.assertEqual((len(staged), len(working)), (1369, 1369))
        self.assertEqual(staged, (EXAMPLES / "clean.ipynb").read_bytes())
        self.assertEqual(working, (EXAMPLES / "wrong-clean.ipynb").read_bytes())
        self.assertNotEqual(working, staged)
        self.assertEqual(working, staged.replace(b"gain = 2", b"gain = 3"))


if __name__ == "__main__":
    unittest.main()
