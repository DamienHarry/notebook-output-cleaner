"""Rebuild a deterministic, uncompressed Python application from reviewed files."""

import argparse
import hashlib
import io
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = (
    "notebook_tool.py",
    "notebook_clean.py",
    "staged_notebooks.py",
    "LICENSE",
    "examples/staged.ipynb",
    "examples/working.ipynb",
    "examples/clean.ipynb",
    "examples/wrong-clean.ipynb",
)


def build():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name in FILES:
            path = ROOT / name
            if path.is_symlink() or not path.is_file():
                raise ValueError("Expected a regular source file")
            entry = zipfile.ZipInfo("__main__.py" if name == "notebook_tool.py" else name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, path.read_bytes().replace(b"\r\n", b"\n"))
    return stream.getvalue()


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path, help="create a new .pyz file")
    group.add_argument("--check", type=Path, help="check an existing .pyz without running it")
    args = parser.parse_args(argv)
    file = args.out or args.check
    if file.suffix.lower() != ".pyz":
        parser.error("Use a .pyz filename.")
    try:
        data = build()
        if args.out:
            with file.open("xb") as out:
                out.write(data)
        else:
            if file.is_symlink() or not file.is_file():
                raise ValueError("Expected a regular application file")
            with file.open("rb") as saved:
                if saved.read(len(data) + 1) != data:
                    print("The download differs from this checkout.", file=sys.stderr)
                    return 1
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    print(hashlib.sha256(data).hexdigest() + "  " + file.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
