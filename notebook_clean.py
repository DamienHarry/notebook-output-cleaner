"""Clear Jupyter output and execution state while preserving notebook source."""

import argparse
import copy
import json
import math
from decimal import Decimal, InvalidOperation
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


def read_bytes(path):
    return sys.stdin.buffer.read() if str(path) == "-" else path.read_bytes()


def read_notebook(path):
    return json.loads(
        read_bytes(path).decode("utf-8-sig"),
        object_pairs_hook=unique_properties,
        parse_constant=invalid_number,
    )


def _decimal(token):
    # Keep the spelling in the original bytes and unrounded values for the
    # independent equality check. Reject overflow consistently with the CLI.
    if not math.isfinite(float(token)):
        raise ValueError("numeric value out of range")
    try:
        return Decimal(token)
    except InvalidOperation:
        raise ValueError("invalid number") from None


def _parse(text):
    return json.loads(
        text,
        object_pairs_hook=unique_properties,
        parse_constant=invalid_number,
        parse_float=_decimal,
    )


def _next(text, offset):
    while text[offset] in " \r\n\t":
        offset += 1
    return offset


def _members(text, start):
    """Immediate keys or array indices and raw spans, after full validation."""
    decoder = json.JSONDecoder()
    mapping = text[start] == "{"
    pos = _next(text, start + 1)
    index = 0
    while text[pos] not in "}]":
        before = pos
        if mapping:
            key, pos = decoder.raw_decode(text, pos)
            pos = _next(text, _next(text, pos) + 1)  # colon
        else:
            key = index
        end = decoder.raw_decode(text, pos)[1]
        yield key, (before, pos, end)
        index += 1
        pos = _next(text, end)
        if text[pos] == ",":
            pos = _next(text, pos + 1)


def _drop(text, region, name):
    """Remove exactly one member and the necessary separator."""
    _, start, end = region
    fields = dict(_members(text, start))
    names = list(fields)
    index = names.index(name)
    if len(names) == 1:
        return start + 1, end - 1, ""
    if index == 0:
        return fields[name][0], fields[names[1]][0], ""
    return fields[names[index - 1]][2], fields[name][2], ""


def _cell_edits(text, start, cell):
    fields = dict(_members(text, start))
    edits = []
    metadata = cell.get("metadata", {})
    if "execution" in metadata:
        edits.append(_drop(text, fields["metadata"], "execution"))
    missing = []
    for key, value in (("outputs", "[]"), ("execution_count", "null")):
        if key not in fields:
            missing.append((key, value))
        elif (key == "outputs" and cell[key]) or (
            key == "execution_count" and cell[key] is not None
        ):
            _, left, right = fields[key]
            edits.append((left, right, value))
    if missing:
        first = next(iter(fields.values()))
        # The cell_type key is required, so the object already has a member.
        last_end = next(reversed(fields.values()))[2]
        gap = text[start + 1 : first[0]]
        colon = text[json.JSONDecoder().raw_decode(text, first[0])[1] : first[1]]
        insertion = "".join("," + gap + json.dumps(key) + colon + value for key, value in missing)
        edits.append((last_end, last_end, insertion))
    return edits


def preserve_bytes(raw):
    """Clean by splicing JSON tokens. Verify the result against the object transform."""
    prefix = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    text = raw[len(prefix) :].decode("utf-8")
    original = _parse(text)
    expected, stats = clean_notebook(original)
    for index, cell in enumerate(original["cells"], 1):
        if cell["cell_type"] not in ("code", "markdown", "raw"):
            raise ValueError(f"unrecognized cell type in cell {index}")
        source = cell.get("source")
        if not isinstance(source, str) and not (
            isinstance(source, list) and all(isinstance(part, str) for part in source)
        ):
            raise ValueError(f"invalid source in cell {index}")
        if not isinstance(cell.get("metadata", {}), dict):
            raise ValueError(f"invalid metadata in cell {index}")
    root = dict(_members(text, _next(text, 0)))
    edits = []
    if stats["widget_state"]:
        edits.append(_drop(text, root["metadata"], "widgets"))
    changed = 0
    for index, (_, start, _) in _members(text, root["cells"][1]):
        cell = original["cells"][index]
        if cell["cell_type"] == "code":
            replacements = _cell_edits(text, start, cell)
            if replacements:
                changed += 1
                edits.extend(replacements)
    segments = []
    last = 0
    for left, right, replacement in sorted(edits):
        if not last <= left <= right <= len(text):
            raise ValueError("invalid edit boundary")
        segments.extend((text[last:left], replacement))
        last = right
    segments.append(text[last:])
    result = "".join(segments)
    if _parse(result) != expected:
        raise ValueError("cleaning verification failed")
    output = prefix + result.encode("utf-8")
    stats.update(changed_cells=changed, before_bytes=len(raw), after_bytes=len(output))
    return output, stats


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="+", help="input .ipynb or - for stdin")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("-o", "--output", type=Path, help="new output path (default: stdout)")
    actions.add_argument(
        "--check",
        action="store_true",
        help="check one or more inputs without writing (0 clean, 1 dirty, 2 error)",
    )
    parser.add_argument(
        "--preserve",
        action="store_true",
        help="edit only execution state, keeping original formatting and number tokens",
    )
    parser.add_argument("--summary", action="store_true", help="report counts to stderr")
    args = parser.parse_args(argv)
    if len(args.input) > 1 and not args.check:
        parser.error("multiple notebooks require --check")
    if args.input.count(Path("-")) > 1:
        parser.error("stdin can be read only once")

    status = 0
    for path in args.input:
        try:
            if args.preserve:
                raw = read_bytes(path)
                result, stats = preserve_bytes(raw)
                changed = raw != result
            else:
                original = read_notebook(path)
                notebook, stats = clean_notebook(original)
                # Validate the entire output before opening a destination, including
                # numbers such as 1e999 that may overflow during JSON parsing.
                result = (
                    json.dumps(notebook, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
                ).encode("utf-8")
                changed = notebook != original
            if args.check:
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
