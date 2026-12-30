"""Run real Git operations only in isolated, disposable repositories."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import staged_notebooks as staged
from notebook_clean import preserve_bytes

TOOL = Path(__file__).with_name("staged_notebooks.py").resolve()


def sample(source="PRIVATE_CODE", indent=1, ending=b"\n"):
    metadata = {"widgets": {"example": {}}, "other": 42}
    data = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": metadata,
        "cells": [
            {
                "cell_type": "code",
                "id": "code",
                "source": source,
                "metadata": {"execution": {"started": "then"}, "tags": ["demo"]},
                "outputs": [{"output_type": "stream", "name": "stdout", "text": "PRIVATE_TEXT"}],
                "execution_count": 7,
            },
            {
                "cell_type": "markdown",
                "id": "markdown",
                "source": "note",
                "metadata": {},
                "attachments": {"p.png": {"image/png": "AAAA"}},
            },
        ],
    }
    return json.dumps(data, indent=indent).encode() + ending


@unittest.skipUnless(shutil.which("git"), "git is needed for index integration tests")
class IndexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.root = self.folder / "fixture"
        self.root.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(
            HOME=str(self.folder),
            XDG_CONFIG_HOME=str(self.folder),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_ATTR_NOSYSTEM="1",
            GIT_AUTHOR_NAME="Fixture",
            GIT_COMMITTER_NAME="Fixture",
            GIT_AUTHOR_EMAIL="fixture@example.invalid",
            GIT_COMMITTER_EMAIL="fixture@example.invalid",
        )
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.git("init", "-q", "--template=")
        self.git("config", "core.autocrlf", "false")

    def git(self, *args, data=b""):
        return staged.git(self.root, *args, data=data)

    def tool(self, *args, code=0, cwd=None):
        reply = subprocess.run(
            [sys.executable, "-B", str(TOOL), *args],
            cwd=cwd or self.root,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(reply.returncode, code, reply.stderr)
        if "--names" not in args:
            self.assertNotIn(b"PRIVATE", reply.stdout + reply.stderr)
        return reply

    def add(self, path="PRIVATE_NAME.ipynb", raw=None):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(raw if raw is not None else sample())
        self.git("add", "--", path)
        return file

    def test_example_preview_apply_and_commit_use_only_the_staged_version(self):
        def example(name):
            return (TOOL.parent / "examples" / (name + ".ipynb")).read_bytes()

        staged_version, working = example("staged"), example("working")
        path = self.add("PRIVATE_CALIBRATION.ipynb", staged_version)
        path.write_bytes(working)
        before = self.git("ls-files", "-sz")
        report = json.loads(self.tool("--check", "--json", code=1).stdout)
        self.assertEqual((report["before_bytes"], report["after_bytes"]), (2177, 1369))
        self.assertNotIn("path", report["items"][0])
        self.assertEqual(self.git("ls-files", "-sz"), before)
        dest = self.folder / "compare"
        self.tool("--preview", dest)
        self.assertEqual((dest / "001-staged.ipynb").read_bytes(), staged_version)
        self.assertEqual((dest / "001-clean.ipynb").read_bytes(), example("clean"))
        self.assertEqual(self.git("ls-files", "-sz"), before)
        self.tool("--apply")
        self.tool("--check")
        self.git("commit", "-qm", "sensor example")
        saved = self.git("show", "HEAD:" + path.name)
        self.assertEqual(saved, example("clean"))
        self.assertNotEqual(saved, example("wrong-clean"))
        self.assertEqual(path.read_bytes(), working)
        self.assertEqual(self.git("diff", "--name-only"), path.name.encode() + b"\n")

    def test_partial_stage_is_cleaned_without_adding_unstaged_source(self):
        p = self.add()
        self.git("commit", "-qm", "fixture")
        staged_version = sample("x = 1")
        working_version = sample("x = 2")
        self.add(p.name, staged_version)
        p.write_bytes(working_version)
        note = self.add("other.txt", b"other staged bytes\n")
        note.write_bytes(b"local edit\n")
        before = self.git("ls-files", "--stage", "-z")
        out = json.loads(self.tool("--json", code=1).stdout)
        self.assertEqual([out["notebooks"], out["changed"], out["outputs"]], [1, 1, 1])
        self.assertEqual(self.git("ls-files", "--stage", "-z"), before)
        self.assertEqual(json.loads(self.tool("--apply", "--json").stdout)["changed"], 1)
        self.assertEqual(self.git("show", ":" + p.name), preserve_bytes(staged_version)[0])
        self.assertEqual(self.git("show", ":" + note.name), b"other staged bytes\n")
        self.assertEqual(p.read_bytes(), working_version)
        self.assertEqual(note.read_bytes(), b"local edit\n")
        self.assertEqual(self.git("show", "HEAD:" + p.name), sample())
        self.tool("--check")
        self.assertEqual(json.loads(self.tool("--apply", "--json").stdout)["changed"], 0)

    def test_unborn_head_untracked_and_notebook_missing_on_disk(self):
        p = self.add("unit.ipynb")
        p.unlink()
        (self.root / "ignored.ipynb").write_bytes(sample())
        result = json.loads(self.tool("--apply", "--json").stdout)
        self.assertEqual(result["notebooks"], 1)
        self.assertEqual(self.git("show", ":unit.ipynb"), preserve_bytes(sample())[0])
        self.assertFalse(p.exists())
        self.assertEqual(self.git("ls-files", "-z"), b"unit.ipynb\0")

    def test_preview_is_private_numbered_and_refuses_existing_and_worktree_paths(self):
        self.add()
        target = self.folder / "preview"
        before = self.git("ls-files", "-sz")
        self.tool("--preview", target)
        self.assertEqual((target / "001-staged.ipynb").read_bytes(), sample())
        self.assertEqual((target / "001-clean.ipynb").read_bytes(), preserve_bytes(sample())[0])
        self.assertEqual(
            set(f.name for f in target.iterdir()), {"001-clean.ipynb", "001-staged.ipynb"}
        )
        self.tool("--preview", target, code=2)
        self.tool("--preview", self.root / "bad", code=2)
        self.assertFalse((self.root / "bad").exists())
        self.assertEqual(self.git("ls-files", "-sz"), before)

    def test_staged_notebooks_only_deleted_intent_to_add_and_unmodified_are_ignored(self):
        removed, unchanged = self.add("old.ipynb"), self.add("baseline.ipynb")
        self.git("commit", "-qm", "base")
        self.git("rm", "-q", removed.name)
        unchanged.write_bytes(sample("new"))
        (self.root / "planned.ipynb").write_bytes(sample())
        self.git("add", "-N", "--", "planned.ipynb")
        report = json.loads(self.tool("--json").stdout)
        self.assertEqual(report["notebooks"], 0)
        self.assertEqual(self.git("show", ":baseline.ipynb"), sample())

    def test_changing_only_outputs_can_return_the_index_to_head(self):
        cleaned = preserve_bytes(sample())[0]
        p = self.add("data.ipynb", cleaned)
        self.git("commit", "-qm", "clean")
        self.add(p.name, sample())
        self.tool("--apply")
        self.assertEqual(self.git("diff", "--cached", "--raw"), b"")
        self.assertEqual(p.read_bytes(), sample())

    def test_invalid_book_aborts_every_change(self):
        self.add("a.ipynb")
        self.add("z-PRIVATE.ipynb", b'{"nbformat":4,"cells":[],"cells":[]}')
        before = self.git("ls-files", "--stage")
        reply = self.tool("--apply", code=2)
        self.assertIn(b"item 2", reply.stderr)
        self.assertFalse(reply.stdout)
        self.assertEqual(before, self.git("ls-files", "--stage"))
        self.assertEqual(self.git("show", ":a.ipynb"), sample())

    def test_unicode_quotes_backslashes_bom_crlf_executable_and_no_final_lf(self):
        names = ["-draft.IPYNB", "a b/小组 🙂.ipynb", "new/space in name.ipynb"]
        if os.name != "nt":
            names += [
                '.quoted"\t\nfile.ipynb',
                "sl\\ash.ipynb",
                "[a]*.ipynb",
                os.fsdecode(b"arbitrary-\xff.ipynb"),
            ]
        versions = []
        for i, name in enumerate(names):
            data = sample(
                f"x={i}", indent=None if i % 2 else 2, ending=b"" if i % 3 == 0 else b"\n"
            )
            data = b"\xef\xbb\xbf" + data.replace(b"\n", b"\r\n")
            versions.append(data)
            self.add(name, data)
        self.git("update-index", "--chmod=+x", "--", names[0])
        self.tool("--apply", cwd=self.root / "new")
        for path, data in zip(names, versions):
            self.assertEqual(self.git("show", ":" + path), preserve_bytes(data)[0])
            self.assertEqual((self.root / path).read_bytes(), data)
        self.assertIn(b"100755", self.git("ls-files", "-s", "--", names[0]))
        result = json.loads(self.tool("--names", "--json").stdout)
        self.assertEqual({item["path"] for item in result["items"]}, set(names))

    def test_staged_rename_uses_the_new_location(self):
        self.add("old.ipynb")
        self.git("commit", "-qm", "init")
        self.git("mv", "old.ipynb", "new.ipynb")
        self.tool("--apply")
        self.assertEqual(self.git("ls-files"), b"new.ipynb\n")
        self.assertEqual(self.git("show", ":new.ipynb"), preserve_bytes(sample())[0])
        self.assertEqual((self.root / "new.ipynb").read_bytes(), sample())

    def test_stale_preimage_or_selection_is_rejected(self):
        self.add("a.ipynb")
        self.add("b.ipynb")
        books = staged.inspect(self.root)
        self.add("c.ipynb")
        with self.assertRaises(staged.StageError) as exc:
            staged.update(self.root, books)
        self.assertEqual(exc.exception.code, "changed")
        books = staged.inspect(self.root)
        self.add("b.ipynb", sample("something else"))
        current = self.git("ls-files", "-s")
        with self.assertRaises(staged.StageError):
            staged.update(self.root, books)
        self.assertEqual(self.git("ls-files", "-s"), current)
        self.assertEqual(self.git("show", ":a.ipynb"), sample())

    def test_alternate_index_remains_independent(self):
        self.add("primary.ipynb")
        original = self.git("ls-files", "-s")
        with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": str(self.folder / "alternate.index")}):
            self.add("alternate.ipynb")
            self.tool("--apply")
            self.assertEqual(self.git("ls-files"), b"alternate.ipynb\n")
            self.assertEqual(self.git("show", ":alternate.ipynb"), preserve_bytes(sample())[0])
        self.assertEqual(self.git("ls-files", "-s"), original)

    def test_refuses_non_regular_entries_and_ignores_an_existing_index_lock(self):
        self.add()
        before = self.git("ls-files", "-s")
        lock = self.root / ".git" / "index.lock"
        lock.write_bytes(b"locked")
        try:
            self.tool("--check", code=1)
            self.tool("--apply", code=2)
            self.assertEqual(lock.read_bytes(), b"locked")
            self.assertEqual(self.git("ls-files", "-s"), before)
        finally:
            lock.unlink()
        oid = self.git("hash-object", "-w", "--stdin", data=b"target").decode().strip()
        self.git("update-index", "--add", "--cacheinfo", "120000," + oid + ",link.ipynb")
        self.tool("--apply", code=2)
        self.assertEqual(self.git("show", ":link.ipynb"), b"target")
        self.assertEqual(self.git("show", ":PRIVATE_NAME.ipynb"), sample())

    def test_conflicts_abort_before_editing(self):
        self.add()
        path = b"other.ipynb"
        ids = [self.git("hash-object", "-w", "--stdin", data=b).strip() for b in (b"a", b"b")]
        info = b"".join(
            b"100644 " + oid + b" " + str(n).encode() + b"\t" + path + b"\0"
            for n, oid in enumerate(ids, 2)
        )
        self.git("update-index", "-z", "--index-info", data=info)
        old = self.git("ls-files", "-s")
        out = self.tool("--apply", code=2)
        self.assertIn(b"conflicts", out.stderr)
        self.assertEqual(self.git("ls-files", "-s"), old)

    def test_bounds_and_off_repository_errors_are_private(self):
        self.add()
        self.tool("--apply", cwd=self.folder, code=2)
        for setting in ("MAX_BOOKS", "MAX_BYTES", "MAX_BLOB"):
            with mock.patch.object(staged, setting, 0):
                with self.assertRaises(staged.StageError) as ctx:
                    staged.inspect(self.root)
                self.assertEqual(ctx.exception.code, "limit")
        self.assertEqual(self.git("show", ":PRIVATE_NAME.ipynb"), sample())

    def test_relative_alternate_index_from_a_subdirectory(self):
        self.add("primary.ipynb")
        original = self.git("ls-files", "-s")
        base = self.root / "sub"
        base.mkdir()
        with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": str(base / "shelf.idx")}):
            self.add("other.ipynb")
        with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": "shelf.idx"}):
            self.tool("--apply", cwd=base)
        self.assertFalse((self.root / "shelf.idx").exists())
        self.assertEqual(self.git("ls-files", "-s"), original)
        with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": str(base / "shelf.idx")}):
            self.assertEqual(self.git("show", ":other.ipynb"), preserve_bytes(sample())[0])

    def test_only_reviewed_bytes_can_reach_git_even_with_equal_clean_file_sizes(self):
        def example(name):
            return (TOOL.parent / "examples" / (name + ".ipynb")).read_bytes()

        path = self.add("PRIVATE_calibration.ipynb", example("staged"))
        path.write_bytes(example("working"))
        target = self.folder / "private review"
        saved = json.loads(self.tool("--save-review", target, "--json").stdout)
        self.assertEqual(saved["action"], "save-review")
        self.assertEqual(saved["after_bytes"], 1369)
        self.assertEqual((target / "001-clean.ipynb").read_bytes(), example("clean"))
        stamp = (target / "review.stamp").read_bytes()
        self.assertRegex(stamp, rb"^notebook-review/1 [0-9a-f]{64}\n$")
        self.assertNotIn(b"PRIVATE", stamp)
        self.tool("--save-review", target, code=2)
        # The on-disk experiment is safe until someone stages it again.
        self.tool("--check-review", target)
        self.git("add", "--", path.name)
        other = json.loads(self.tool("--check", "--json", code=1).stdout)
        self.assertEqual(other["after_bytes"], saved["after_bytes"])
        self.assertEqual(other["outputs"], saved["outputs"])
        self.assertNotEqual(example("wrong-clean"), example("clean"))
        self.tool("--check-review", target, code=2)
        self.tool("--apply-reviewed", target, code=2)
        self.assertEqual(self.git("show", ":" + path.name), example("working"))
        # Restoring exactly the approved selection makes the same review usable.
        self.add(path.name, example("staged"))
        path.write_bytes(example("working"))
        note = self.add("other.txt", b"unrelated")
        note.write_bytes(b"local")
        result = self.tool("--apply-reviewed", target, "--json")
        report = json.loads(result.stdout)
        self.assertEqual(report["action"], "apply-reviewed")
        self.assertEqual(report["items"], saved["items"])
        self.tool("--check-review", target, code=2)
        self.git("commit", "-qm", "checked")
        self.assertEqual(self.git("show", "HEAD:" + path.name), example("clean"))
        self.assertEqual(path.read_bytes(), example("working"))
        self.assertEqual(self.git("show", "HEAD:other.txt"), b"unrelated")
        self.assertEqual(note.read_bytes(), b"local")

    def test_review_covers_clean_notebooks_modes_renames_and_the_whole_batch(self):
        first = self.add("first.ipynb")
        second = self.add("other.ipynb")
        clean = self.add("safe.ipynb", preserve_bytes(sample())[0])
        target = self.folder / "group"
        self.tool("--save-review", target)
        self.assertEqual(len(list(target.iterdir())), 5)

        def veto():
            before = self.git("ls-files", "-sz")
            self.tool("--apply-reviewed", target, code=2)
            self.assertEqual(self.git("ls-files", "-sz"), before)
            self.assertEqual(self.git("show", ":" + first.name), sample())

        self.add(clean.name, preserve_bytes(sample("different"))[0])
        veto()
        self.add(clean.name, preserve_bytes(sample())[0])
        self.git("update-index", "--chmod=+x", "--", second.name)
        veto()
        self.git("update-index", "--chmod=-x", "--", second.name)
        self.git("mv", "--", second.name, "renamed.ipynb")
        veto()
        self.git("mv", "--", "renamed.ipynb", second.name)
        self.tool("--check-review", target)
        self.add("third.ipynb")
        veto()
        self.git("rm", "--cached", "--", "third.ipynb", second.name)
        veto()

    def test_review_never_applies_modified_missing_or_extra_copies(self):
        path = self.add()
        target = self.folder / "group"
        self.tool("--preview", target)
        self.tool("--apply-reviewed", target, code=2)
        target = self.folder / "saved"
        self.tool("--save-review", target)
        for item in sorted(target.iterdir()):
            raw = item.read_bytes()
            item.write_bytes(raw[:-1] + b"!")
            self.tool("--apply-reviewed", target, code=2)
            item.unlink()
            self.tool("--check-review", target, code=2)
            item.write_bytes(raw)
        (target / "999-extra.IPYNB").write_bytes(b"extra")
        self.tool("--apply-reviewed", target, code=2)
        self.assertEqual(self.git("show", ":" + path.name), sample())

    def test_review_with_no_changes_and_an_alternate_index(self):
        target = self.folder / "review"
        self.tool("--save-review", target)
        self.assertEqual([p.name for p in target.iterdir()], ["review.stamp"])
        self.tool("--apply-reviewed", target)
        self.add()
        self.tool("--apply-reviewed", target, code=2)
        target = self.folder / "another"
        self.tool("--save-review", target)
        alt = self.folder / "alt.idx"
        shutil.copyfile(self.root / ".git" / "index", alt)
        with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": str(alt)}):
            self.tool("--check-review", target, code=2)
            self.tool("--apply-reviewed", target, code=2)
        self.tool("--check-review", target)

    def test_review_round_trip_from_subfolder_handles_missing_working_file(self):
        path = self.add("nested/PRIVATE · 讲义.ipynb")
        path.unlink()
        target = self.folder / "saved review"
        self.tool("--save-review", target, cwd=path.parent)
        (target / "notes.txt").write_text("local notes")
        self.tool("--check-review", target)
        self.tool("--apply-reviewed", target, cwd=path.parent)
        self.assertFalse(path.exists())
        self.tool("--check")

    def test_review_rejects_private_copies_in_a_worktree_or_behind_links(self):
        path = self.add()
        self.tool("--save-review", self.root / "copies", code=2)
        target = self.folder / "outside"
        self.tool("--save-review", target)
        shutil.copytree(target, self.root / "copy")
        self.tool("--check-review", self.root / "copy", code=2)
        if os.name == "posix":
            link = self.folder / "linked"
            link.symlink_to(target, target_is_directory=True)
            self.tool("--apply-reviewed", link, code=2)
            staged_copy = target / "001-staged.ipynb"
            staged_copy.unlink()
            staged_copy.symlink_to(path)
            self.tool("--apply-reviewed", target, code=2)
            staged_copy.unlink()
            os.mkfifo(staged_copy)
            self.tool("--apply-reviewed", target, code=2)
        self.assertEqual(self.git("show", ":" + path.name), sample())

    def test_change_while_validating_review_is_detected_before_applying(self):
        self.add("first.ipynb")
        target = self.folder / "review"
        self.tool("--save-review", target)
        original = staged.expect_copy

        def change_during_check(path, data):
            original(path, data)
            if path.name == "001-clean.ipynb":
                self.add("second.ipynb")

        with mock.patch.object(staged, "expect_copy", change_during_check):
            with self.assertRaises(staged.StageError) as exc:
                staged.check_review(self.root, staged.inspect(self.root), target)
            self.assertEqual(exc.exception.code, "changed")
        self.assertEqual(self.git("show", ":first.ipynb"), sample())
