import unittest

from notebook_clean import clean_notebook


class CleanerTests(unittest.TestCase):
    def test_preserves_source_and_removes_execution_state(self):
        cell = {
            "cell_type": "code",
            "id": "x",
            "source": ["print(2)"],
            "execution_count": 7,
            "outputs": [{"output_type": "stream", "text": "2"}],
            "metadata": {"tags": ["demo"], "execution": {"started": "earlier"}},
        }
        doc = {
            "nbformat": 4,
            "nbformat_minor": 5,
            "cells": [cell],
            "metadata": {"widgets": {"example": {}}, "other": 42},
        }
        cleaned, count = clean_notebook(doc)
        self.assertEqual(count, {"code_cells": 1, "outputs": 1, "widget_state": True})
        self.assertEqual(cleaned["cells"][0]["source"], cell["source"])
        self.assertEqual(cleaned["cells"][0]["metadata"], {"tags": ["demo"]})
        self.assertEqual(cleaned["metadata"], {"other": 42})
        self.assertEqual(cleaned["cells"][0]["outputs"], [])
        self.assertIsNone(cleaned["cells"][0]["execution_count"])
        self.assertTrue(cell["outputs"])
        self.assertEqual(clean_notebook(cleaned)[0], cleaned)

    def test_markdown_attachments_survive(self):
        cell = {
            "cell_type": "markdown",
            "source": "![](attachment:plot.png)",
            "attachments": {"plot.png": {"image/png": "sample"}},
        }
        cleaned, _ = clean_notebook({"nbformat": 4, "cells": [cell]})
        self.assertEqual(cleaned["cells"][0], cell)

    def test_rejects_invalid_cells(self):
        with self.assertRaises(ValueError):
            clean_notebook({"nbformat": 4, "cells": ["invalid"]})


if __name__ == "__main__":
    unittest.main()
