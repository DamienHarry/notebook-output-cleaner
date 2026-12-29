"""Rebuild fictional notebook fixtures with the standard library."""

import base64
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from notebook_clean import preserve_bytes  # noqa: E402

diagram = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="160" height="50" viewBox="0 0 160 50">'
    '<path d="M14 38H146M20 29L78 12L139 20" fill="none" stroke="#086254" stroke-width="3"/>'
    "</svg>"
)


def create(gain):
    title = {
        "cell_type": "markdown",
        "id": "intro",
        "metadata": {},
        "source": ["# Sensor calibration\n", "![Readings](attachment:readings.svg)"],
        "attachments": {
            "readings.svg": {"image/svg+xml": base64.b64encode(diagram.encode()).decode()}
        },
    }
    readings = [3, 5, 4]
    scaled = [gain * n for n in readings]
    code = [
        [f"gain = {gain}\n", "readings = [3, 5, 4]"],
        ["scaled = [gain * n for n in readings]\n", "print(scaled)"],
        ["sum(scaled) / len(scaled)"],
    ]
    outputs = [
        [],
        [{"output_type": "stream", "name": "stdout", "text": [str(scaled) + "\n"]}],
        [
            {
                "output_type": "execute_result",
                "execution_count": 3,
                "metadata": {},
                "data": {"text/plain": [str(sum(scaled) / len(scaled))]},
            }
        ],
    ]
    cells = [title]
    for i, source in enumerate(code, 1):
        execution = {
            "iopub.status.busy": f"2025-01-02T12:0{i}:02.010Z",
            "iopub.status.idle": f"2025-01-02T12:0{i}:02.120Z",
        }
        cells.append(
            {
                "cell_type": "code",
                "id": f"step-{i}",
                "metadata": {"tags": ["lesson"], "execution": execution},
                "execution_count": i,
                "source": source,
                "outputs": outputs[i - 1],
            }
        )
    obj = {
        "cells": cells,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "widgets": {
                "application/vnd.jupyter.widget-state+json": {
                    "state": {},
                    "version_major": 2,
                    "version_minor": 0,
                }
            },
            "calibration": "EXACT_DECIMAL",
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    text = json.dumps(obj, indent=1, ensure_ascii=False).replace(
        '"EXACT_DECIMAL"', "0.1234567890123456789"
    )
    return (text + "\n").encode()


def examples():
    staged = create(2)
    working = create(3)
    return {
        "staged.ipynb": staged,
        "clean.ipynb": preserve_bytes(staged)[0],
        "working.ipynb": working,
        "wrong-clean.ipynb": preserve_bytes(working)[0],
    }


if __name__ == "__main__":
    for name, data in examples().items():
        (HERE / name).write_bytes(data)
