"""Raw token invariants in compact and pretty-printed notebooks."""

from decimal import Decimal
import json
from pathlib import Path
import random
import subprocess
import sys
import unittest

from notebook_clean import preserve_bytes, clean_notebook

TOOL = Path(__file__).with_name("notebook_clean.py")


class PreserveTests(unittest.TestCase):
    def test_only_the_expected_tokens_change(self):
        original = (
            b'\xef\xbb\xbf{\r\n  "nbformat": 4,\r\n  "cells": [\r\n'
            b'    {"source":["\\u661f\\n","x = 1"],"cell_type":"code",'
            b'"id":"c", "metadata" : {"tags":["one"], "execution":{"started":"private"}},'
            b'"outputs": [ {"text":"\\u2600","type":"display"} ],"execution_count":2},\r\n'
            b'    {"cell_type":"markdown","source":"note","attachments":{"a":{"url":"img"}}}\r\n'
            b'  ],\r\n  "metadata":{"widgets":{"state":true},"scale":1.234567890123456789,'
            b'"large":4.00e+123,"tiny":-0.0000e-321,"id":9007199254740993}\r\n}'
        )
        expected = (
            original.replace(b', "execution":{"started":"private"}', b"")
            .replace(b'[ {"text":"\\u2600","type":"display"} ]', b"[]")
            .replace(b'"execution_count":2', b'"execution_count":null')
            .replace(b'"widgets":{"state":true},', b"")
        )
        clean, stats = preserve_bytes(original)
        self.assertEqual(clean, expected)
        self.assertEqual(preserve_bytes(clean)[0], clean)
        self.assertEqual(
            stats,
            dict(
                code_cells=1,
                changed_cells=1,
                outputs=1,
                widget_state=True,
                before_bytes=len(original),
                after_bytes=len(clean),
            ),
        )

    def test_escaped_member_names_and_values_that_look_like_syntax(self):
        raw = rb'{"nbformat":4,"c\u0065lls":[{"s\u006furce":"A: {\"outputs\":[1]}","cell_type":"code","outputs":[{"text":"} ] \\ \n"}],"metadata":{"\u0065xecution":{},"x":[{"widgets":24}]},"execution_count":0}],"metadata":{"wi\u0064gets":null}}'
        out, stats = preserve_bytes(raw)
        self.assertIn(rb'"s\u006furce":"A: {\"outputs\":[1]}"', out)
        self.assertIn(rb'"c\u0065lls"', out)
        self.assertEqual(json.loads(out)["metadata"], {})
        self.assertIn(b'[{"widgets":24}]', out)
        self.assertEqual(stats["changed_cells"], 1)

    def test_missing_fields_are_inserted_in_the_local_style(self):
        data = b'{"nbformat":4,"cells":[{\n   "cell_type" : "code",\n   "source" : "v=1"\n}]}'
        new = data.replace(b'"v=1"', b'"v=1",\n   "outputs" : [],\n   "execution_count" : null')
        self.assertEqual(preserve_bytes(data)[0], new)
        self.assertEqual(preserve_bytes(new)[0], new)

    def test_keep_empty_output_spacing_metadata_and_nested_lookalikes(self):
        raw = rb'{"nbformat":4,"cells":[{"cell_type":"code","source":[],"outputs":[   ],"execution_count":null,"metadata":{"tags":["out"],"extra":{"execution":{}}}},{"cell_type":"raw","metadata":{"execution":123},"source":""}]}   '
        self.assertEqual(preserve_bytes(raw)[0], raw)
        self.assertEqual(preserve_bytes(raw)[1]["changed_cells"], 0)

    def test_refuses_invalid_documents_before_output(self):
        for token in [
            b'["bad"]',
            b'[{"cell_type":"raw","source":1}]',
            b'[{"cell_type":"code","source":[],"outputs":false}]',
            b'[{"cell_type":"new","source":"unknown"}]',
            b'[{"cell_type":"markdown","source":"","metadata":[]}]',
        ]:
            with self.assertRaises(ValueError):
                preserve_bytes(b'{"nbformat":4,"cells":' + token + b"}")
        for other in [b'{"x":1,"\\u0078":2}', b"1e999", b"NaN", b"\x80", b"null,"]:
            with self.assertRaises(ValueError):
                preserve_bytes(b'{"nbformat":4,"cells":[],"metadata":{"k":' + other + b"}}")

    def test_cli_preserves_bom_and_streams_to_stdout(self):
        data = b'\xef\xbb\xbf{"nbformat":4,"cells":[],"metadata":{"widgets":2}}'

        def cli(body, *flags):
            return subprocess.run(
                [sys.executable, str(TOOL), "-", "--preserve", *flags],
                input=body,
                capture_output=True,
                timeout=10,
            )

        first = cli(data, "--summary")
        self.assertEqual(first.returncode, 0)
        self.assertEqual(first.stdout, b'\xef\xbb\xbf{"nbformat":4,"cells":[],"metadata":{}}')
        self.assertTrue(json.loads(first.stderr)["widget_state"])
        self.assertEqual(cli(first.stdout, "--check").returncode, 0)
        self.assertEqual(cli(data, "--check").returncode, 1)
        self.assertEqual(cli(b"not json", "--check").returncode, 2)

    def test_500_layouts_keep_untouched_numeric_tokens_and_sources(self):
        rng = random.Random(7371)

        def scramble(obj):
            data = list(obj.items())
            rng.shuffle(data)
            return dict(data)

        for _ in range(500):
            cells = []
            for i in range(rng.randint(1, 6)):
                cell = {
                    "cell_type": rng.choice(["markdown", "code", "code", "raw"]),
                    "id": str(i),
                    "source": ['text "x" \\n\r\n', "知识 ✨\n"],
                    "metadata": {"x": "DECIMAL", "tags": ["one"]},
                }
                if cell["cell_type"] == "code":
                    if rng.randrange(3):
                        cell["metadata"]["execution"] = {"k": True}
                    if rng.randrange(3):
                        cell["outputs"] = [{"data": {"text/plain": ["} , [ ]"]}}] * rng.randrange(4)
                    if rng.randrange(3):
                        cell["execution_count"] = rng.choice([None, 0, 12])
                else:
                    cell["metadata"]["execution"] = "keep"
                cell["metadata"] = scramble(cell["metadata"])
                cells.append(scramble(cell))
            meta = scramble({"widgets": {"nested": [1, 2]}, "extra": "DECIMAL", "next": True})
            doc = scramble({"nbformat": 4, "cells": cells, "metadata": meta})
            content = json.dumps(
                doc,
                ensure_ascii=rng.choice([True, False]),
                indent=rng.choice([None, 0, 2, "\t"]),
                separators=rng.choice([(",", ":"), (", ", " : "), (",\n", ":\t")]),
            )
            raw = content.replace('"DECIMAL"', "0.1234567890123456789").encode()
            if rng.randrange(2):
                raw = raw.replace(b"\n", b"\r\n")
            raw = rng.choice([b"", b"\xef\xbb\xbf"]) + raw + rng.choice([b"", b"\n"])
            out, stats = preserve_bytes(raw)
            self.assertEqual(out.count(b"0.1234567890123456789"), len(cells) + 1)
            self.assertEqual(
                json.loads(out, parse_float=Decimal),
                clean_notebook(json.loads(raw, parse_float=Decimal))[0],
            )
            self.assertEqual(stats["after_bytes"], len(out))
            self.assertEqual(preserve_bytes(out)[0], out)
