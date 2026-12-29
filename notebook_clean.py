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


def unique_properties(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate JSON property")
        result[key] = value
    return result


def invalid_number(value):
    raise ValueError("non-standard numeric constant")


def read_notebook(path):
    raw = sys.stdin.buffer.read() if str(path) == "-" else path.read_bytes()
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_properties,
                      parse_constant=invalid_number)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="+", help="input .ipynb or - for stdin")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("-o", "--output", type=Path, help="new output path (default: stdout)")
    actions.add_argument("--check", action="store_true",
                         help="check one or more inputs without writing (0 clean, 1 dirty, 2 error)")
    parser.add_argument("--summary", action="store_true", help="report counts to stderr")
    args = parser.parse_args(argv)
    if len(args.input) > 1 and not args.check:
        parser.error("multiple notebooks require --check")
    if args.input.count(Path("-")) > 1:
        parser.error("stdin can be read only once")

    status = 0
    for path in args.input:
        try:
            original = read_notebook(path)
            notebook, stats = clean_notebook(original)
            # Validate the entire output before opening a destination, including
            # numbers such as 1e999 that may overflow during JSON parsing.
            result = (json.dumps(notebook, ensure_ascii=False, indent=1,
                                 allow_nan=False) + "\n").encode("utf-8")
            if args.check:
                changed = notebook != original
                if changed:
                    status = max(status, 1)
                    print(f"{path}: needs cleaning", file=sys.stderr)
                if args.summary:
                    print(json.dumps(dict(stats, path=str(path), changed=changed)), file=sys.stderr)
                continue
            if args.output is None:
                sys.stdout.buffer.write(result)
            else:
                with args.output.open("xb") as destination:
                    destination.write(result)
            if args.summary:
                print(json.dumps(stats), file=sys.stderr)
        except (OSError, ValueError, TypeError, RecursionError) as error:
            print(f"{parser.prog}: {path}: {error}", file=sys.stderr)
            status = 2 if args.check else 1
    return status


if __name__ == "__main__":
    raise SystemExit(main())
