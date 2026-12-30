#!/usr/bin/env python3
"""Check the Git index and optionally clear staged Jupyter outputs, leaving local files alone."""

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from notebook_clean import preserve_bytes

MAX_BOOKS = 256
MAX_BLOB = 16 * 1024 * 1024
MAX_BYTES = 64 * 1024 * 1024

MESSAGES = {
    "git": "Open a trusted Git worktree with Git 2.30+ installed. Check access to local objects.",
    "conflict": "Resolve index conflicts before cleaning notebooks.",
    "mode": "A staged notebook is not a regular file. Review file modes and links.",
    "invalid": "A staged file is not a supported UTF-8 nbformat 4 notebook. Check JSON and Git LFS.",
    "limit": "Staged notebook limits exceeded (256 files, 16 MiB each, 64 MiB total).",
    "changed": "The staged selection changed during review. Inspect the index and run again.",
    "review": "Review missing, incomplete or out of date. Save a new review and inspect it.",
    "apply": "Git could not apply the complete change. Review the index, permissions and lock state.",
    "verify": "Git accepted the update but verification failed. Inspect the index before committing.",
    "preview": "Choose a new private folder outside this worktree. Check for partial preview files.",
}


class StageError(Exception):
    def __init__(self, code, number=None):
        super().__init__(MESSAGES[code])
        self.code = code
        self.number = number


@dataclass
class Book:
    path: bytes
    mode: bytes
    oid: bytes
    before: bytes
    after: bytes
    stats: dict

    @property
    def changed(self):
        return self.before != self.after


def git(cwd, *args, data=b"", failure="git"):
    """Do not invoke a shell, run external diff drivers, or echo private Git diagnostics."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"}
    # Some hooks and partial commits use a temporary index. Resolve paths
    # before switching to the repository root, including calls from subdirs.
    for name in (
        "GIT_INDEX_FILE",
        "GIT_DIR",
        "GIT_COMMON_DIR",
        "GIT_WORK_TREE",
        "GIT_OBJECT_DIRECTORY",
    ):
        if env.get(name) and not os.path.isabs(env[name]):
            env[name] = os.path.abspath(env[name])
    try:
        result = subprocess.run(
            [
                "git",
                "--no-pager",
                "--no-replace-objects",
                "--no-optional-locks",
                "--literal-pathspecs",
                "-c",
                "apply.ignoreWhitespace=no",
                *args,
            ],
            cwd=cwd,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            check=False,
        )
    except OSError as exc:
        raise StageError(failure) from exc
    if result.returncode:
        raise StageError(failure)
    return result.stdout


def root_from(cwd):
    line = git(cwd, "rev-parse", "--show-toplevel")
    if not line.endswith(b"\n"):
        raise StageError("git")
    return Path(os.fsdecode(line[:-1]))


def snapshot(root):
    # With rename detection off, a rename is a delete and a fresh addition.
    # Compare to the empty tree automatically for a repository with no HEAD.
    raw = git(
        root,
        "diff",
        "--cached",
        "--raw",
        "--no-abbrev",
        "--no-renames",
        "--no-relative",
        "--no-ext-diff",
        "--no-textconv",
        "--ignore-submodules=none",
        "--ita-invisible-in-index",
        "-z",
        "--",
    )
    items = raw.split(b"\0")
    if items[-1] or len(items) % 2 != 1:
        raise StageError("git")
    selection = {}
    for header, path in zip(items[0::2], items[1::2]):
        parts = header.split()
        if len(parts) != 5 or not path or not header.startswith(b":"):
            raise StageError("git")
        _, mode, _, oid, status = parts
        if status == b"U":
            raise StageError("conflict")
        if status == b"D" or not path.lower().endswith(b".ipynb"):
            continue
        if mode not in (b"100644", b"100755") or status not in (b"A", b"M", b"T"):
            raise StageError("mode")
        if (
            path in selection
            or len(oid) not in (40, 64)
            or not all(c in b"0123456789abcdef" for c in oid)
        ):
            raise StageError("git")
        selection[path] = (mode, oid)
    if len(selection) > MAX_BOOKS:
        raise StageError("limit")
    return selection


def inspect(root):
    selection = snapshot(root)
    books, total = [], 0
    for number, path in enumerate(sorted(selection), 1):
        mode, oid = selection[path]
        obj = oid.decode("ascii")
        try:
            size = int(git(root, "cat-file", "-s", obj))
        except ValueError as exc:
            raise StageError("git", number) from exc
        total += size
        if size > MAX_BLOB or total > MAX_BYTES:
            raise StageError("limit", number)
        raw = git(root, "cat-file", "blob", obj)
        if len(raw) != size:
            raise StageError("git", number)
        try:
            cleaned, stats = preserve_bytes(raw)
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError) as exc:
            raise StageError("invalid", number) from exc
        books.append(Book(path, mode, oid, raw, cleaned, stats))
    return books


def quote(path):
    # Git patch path quoting works for spaces, tabs, line breaks, literal quotes
    # and non-UTF-8 names. Never turn a repository path into an option or command.
    return (
        b'"'
        + b"".join(
            bytes([c]) if 32 <= c < 127 and c not in (34, 92) else b"\\%03o" % c for c in path
        )
        + b'"'
    )


def body(data, sign):
    # Only LF terminates a Git patch line. A CR in the input is data.
    count = data.count(b"\n") + int(not data.endswith(b"\n"))
    lines = sign + data.replace(b"\n", b"\n" + sign)
    if data.endswith(b"\n"):
        return count, lines[:-1]
    return count, lines + b"\n\\ No newline at end of file\n"


def patch(book):
    old, new = quote(b"a/" + book.path), quote(b"b/" + book.path)
    before, removed = body(book.before, b"-")
    after, added = body(book.after, b"+")
    # One whole-file preimage avoids matching a similar cell elsewhere.
    header = b"diff --git %s %s\n--- %s\n+++ %s\n@@ -1,%d +1,%d @@\n" % (
        old,
        new,
        old,
        new,
        before,
        after,
    )
    return header + removed + added


def update(root, books):
    changes = [book for book in books if book.changed]
    if not changes:
        return
    pending = b"".join(patch(book) for book in changes)
    args = ("apply", "--cached", "--whitespace=nowarn", "-p1")
    git(root, *args, "--check", "-", data=pending, failure="apply")
    initial = {b.path: (b.mode, b.oid) for b in books}
    if snapshot(root) != initial:
        raise StageError("changed")
    # One normal Git index transaction, with no --reject or --3way fallback.
    # The patch stays in memory and never goes to stdout or the working tree.
    git(root, *args, "-", data=pending, failure="apply")
    try:
        entries = git(root, "ls-files", "--stage", "--full-name", "-z", "--")
        current = {}
        for entry in entries.split(b"\0"):
            if not entry:
                continue
            header, path = entry.split(b"\t", 1)
            if path in initial:
                mode, oid, stage = header.split()
                if stage != b"0":
                    raise StageError("verify")
                current[path] = (mode, oid)
        for book in books:
            mode, oid = current[book.path]
            if (
                mode != book.mode
                or git(root, "cat-file", "blob", oid.decode("ascii")) != book.after
            ):
                raise StageError("verify")
    except (StageError, KeyError, ValueError, UnicodeError) as exc:
        raise StageError("verify") from exc


def review_key(root, books):
    """Bind this worktree and index to every selected input and proposed output.

    Length prefixes keep arbitrary path bytes unambiguous. The stamp is a
    consistency check for local review, never a signature or a trusted patch.
    """
    raw_index = git(root, "rev-parse", "--git-path", "index")
    if not raw_index.endswith(b"\n"):
        raise StageError("git")
    index = root / os.fsdecode(raw_index[:-1])
    key = hashlib.sha256(b"notebook-review/1\0")

    def add(value):
        key.update(len(value).to_bytes(8, "big"))
        key.update(value)

    add(os.fsencode(root.resolve()))
    add(os.fsencode(index.resolve()))
    for book in books:
        for value in (book.path, book.mode, book.before, book.after):
            add(value)
    return ("notebook-review/1 " + key.hexdigest() + "\n").encode("ascii")


def review_files(books):
    """Only changed notebooks get numbered files. Clean entries still bind the stamp."""
    for number, book in enumerate(books, 1):
        if book.changed:
            yield f"{number:03d}-staged.ipynb", book.before
            yield f"{number:03d}-clean.ipynb", book.after


def private_location(root, destination, error):
    if destination.is_symlink():
        raise StageError(error)
    target = destination.resolve()
    base = root.resolve()
    if target == base or base in target.parents:
        raise StageError(error)
    return target


def preview(root, books, destination, *, reviewed=False):
    """Write a private copy, with the optional stamp last to detect incomplete saves."""
    try:
        target = private_location(root, destination, "preview")
        target.mkdir(mode=0o700, parents=False, exist_ok=False)
        for name, data in review_files(books):
            with (target / name).open("xb") as file:
                file.write(data)
        if reviewed:
            with (target / "review.stamp").open("xb") as file:
                file.write(review_key(root, books))
    except (OSError, RuntimeError) as exc:
        raise StageError("preview") from exc


def expect_copy(path, data):
    """Bound reads by the expected size. Reject symlinks, devices and pipes."""
    entry = path.lstat()
    if not stat.S_ISREG(entry.st_mode) or entry.st_size != len(data):
        raise StageError("review")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as file:
        current = os.fstat(file.fileno())
        if not stat.S_ISREG(current.st_mode) or not os.path.samestat(entry, current):
            raise StageError("review")
        if file.read(len(data) + 1) != data:
            raise StageError("review")


def check_review(root, books, destination):
    """A review can veto a change. No content from it can enter the Git index."""
    try:
        target = private_location(root, destination, "review")
        expect_copy(target / "review.stamp", review_key(root, books))
        names = set()
        for name, data in review_files(books):
            names.add(name)
            expect_copy(target / name, data)
        # Editors may leave unrelated sidecars. An extra notebook is ambiguous.
        with os.scandir(target) as items:
            for item in items:
                if item.name.lower().endswith(".ipynb") and item.name not in names:
                    raise StageError("review")
        if snapshot(root) != {b.path: (b.mode, b.oid) for b in books}:
            raise StageError("changed")
    except (OSError, RuntimeError) as exc:
        raise StageError("review") from exc


def report(books, action, names):
    items = []
    for number, book in enumerate(books, 1):
        item = dict(number=number, changed=book.changed, **book.stats)
        if names:
            item["path"] = os.fsdecode(book.path)
        items.append(item)
    return {
        "format": "notebook-stage/1",
        "action": action,
        "notebooks": len(items),
        "changed": sum(b.changed for b in books),
        "outputs": sum(b.stats["outputs"] for b in books),
        "before_bytes": sum(len(b.before) for b in books),
        "after_bytes": sum(len(b.after) for b in books),
        "items": items,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check", action="store_true", help="read-only check, default (0 clean, 1 dirty, 2 error)"
    )
    mode.add_argument(
        "--preview",
        type=Path,
        metavar="NEW_DIR",
        help="write private before/after pairs to a new directory outside the repository",
    )
    mode.add_argument(
        "--apply", action="store_true", help="clean the staged copies in one Git update"
    )
    mode.add_argument(
        "--save-review",
        type=Path,
        metavar="NEW_DIR",
        help="save private preview pairs and a stamp for this staged selection",
    )
    mode.add_argument(
        "--check-review",
        type=Path,
        metavar="DIR",
        help="verify saved pairs against the Git index without writing",
    )
    mode.add_argument(
        "--apply-reviewed",
        type=Path,
        metavar="DIR",
        help="apply only a matching review, using freshly computed staged content",
    )
    parser.add_argument("--names", action="store_true", help="include private paths in reports")
    parser.add_argument("--json", action="store_true", help="print a machine-readable report")
    args = parser.parse_args(argv)
    action = "apply" if args.apply else "preview" if args.preview is not None else "check"
    try:
        root = root_from(Path.cwd())
        books = inspect(root)
        if args.save_review is not None:
            action = "save-review"
            preview(root, books, args.save_review, reviewed=True)
        elif args.check_review is not None:
            action = "check-review"
            check_review(root, books, args.check_review)
        elif args.apply_reviewed is not None:
            action = "apply-reviewed"
            check_review(root, books, args.apply_reviewed)
            update(root, books)
        elif args.apply:
            update(root, books)
        elif args.preview is not None:
            preview(root, books, args.preview)
    except StageError as exc:
        detail = f" (item {exc.number})" if exc.number else ""
        print(MESSAGES[exc.code] + detail, file=sys.stderr)
        return 2
    summary = report(books, action, args.names)
    if args.json:
        print(json.dumps(summary, ensure_ascii=True, indent=2))
    else:
        print(
            "Staged notebooks",
            summary["notebooks"],
            "|",
            action,
            summary["changed"],
            "| stored outputs",
            summary["outputs"],
        )
        for item in summary["items"]:
            label = (
                json.dumps(item["path"], ensure_ascii=True)
                if args.names
                else f"#{item['number']:03d}"
            )
            print(
                label,
                "|",
                item["changed_cells"],
                "code cells changed |",
                item["before_bytes"],
                "->",
                item["after_bytes"],
                "bytes",
            )
    return int(action == "check" and summary["changed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
