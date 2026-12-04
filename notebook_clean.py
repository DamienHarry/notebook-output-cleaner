"""Clear Jupyter output and execution state while preserving notebook source."""
import argparse
import copy
import json
import sys
from pathlib import Path


def clean_notebook(document):
    """Return a cleaned nbformat 4 document and counts, without changing the input."""
    if not isinstance(document, dict) or document.get("nbformat") != 4:
        raise ValueError("expected an nbformat 4 notebook")
    cells = document.get("cells")
    if not isinstance(cells, list):
        raise ValueError("expected cells to be a list")
    notebook = copy.deepcopy(document)
    metadata = notebook.get("metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("notebook metadata must be an object")
    widget_state = "widgets" in metadata
    metadata.pop("widgets", None)
    code_cells = outputs = 0
    for number, cell in enumerate(notebook["cells"], start=1):
        if not isinstance(cell, dict) or "cell_type" not in cell:
            raise ValueError(f"invalid cell {number}")
        if cell["cell_type"] != "code":
            continue
        original = cell.get("outputs", [])
        if not isinstance(original, list):
            raise ValueError(f"outputs in cell {number} must be a list")
        code_cells += 1
        outputs += len(original)
        cell["outputs"] = []
        cell["execution_count"] = None
        cell_metadata = cell.get("metadata", {})
        if not isinstance(cell_metadata, dict):
            raise ValueError(f"metadata in cell {number} must be an object")
        cell_metadata.pop("execution", None)
    return notebook, {"code_cells": code_cells, "outputs": outputs, "widget_state": widget_state}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="input .ipynb")
    parser.add_argument("-o", "--output", type=Path, help="new output path (default: stdout)")
    parser.add_argument("--summary", action="store_true", help="report removed output to stderr")
    args = parser.parse_args(argv)
    try:
        with args.input.open(encoding="utf-8-sig") as source:
            notebook, stats = clean_notebook(json.load(source))
        result = json.dumps(notebook, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
        if args.output is None:
            sys.stdout.write(result)
        else:
            with args.output.open("x", encoding="utf-8", newline="\n") as destination:
                destination.write(result)
        if args.summary:
            print(json.dumps(stats), file=sys.stderr)
    except (OSError, ValueError, TypeError, RecursionError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
