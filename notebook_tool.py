"""Entry point for the self-contained Notebook Output Cleaner download."""

import argparse
import os
import pkgutil
import sys
import tempfile
from pathlib import Path

import notebook_clean
import staged_notebooks as stage


def example(name):
    # The same four fixtures work in the source tree and the .pyz download.
    return pkgutil.get_data("notebook_clean", "examples/" + name + ".ipynb")


def try_review(folder):
    """Exercise the real Git review flow without reading the caller's index."""
    root = folder / "trial"
    root.mkdir()
    stage.git(root, "init", "-q", "--template=")
    stage.git(root, "config", "core.autocrlf", "false")
    file = root / "lesson.ipynb"
    copies = folder / "review"
    original, experiment = example("staged"), example("working")
    clean = example("clean")
    other, _ = notebook_clean.preserve_bytes(experiment)
    if other != example("wrong-clean") or clean == other or len(clean) != len(other):
        raise ValueError("Unexpected example")

    def add(content):
        file.write_bytes(content)
        stage.git(root, "add", "--", file.name)

    add(original)
    stage.preview(root, stage.inspect(root), copies, reviewed=True)
    add(experiment)
    try:
        stage.check_review(root, stage.inspect(root), copies)
    except stage.StageError as exc:
        if exc.code != "review":
            raise
    else:
        raise ValueError("A stale review passed")
    if stage.git(root, "show", ":" + file.name) != experiment:
        raise ValueError("The read-only check changed the index")

    add(original)
    file.write_bytes(experiment)
    books = stage.inspect(root)
    stage.check_review(root, books, copies)
    stage.update(root, books)
    if stage.git(root, "show", ":" + file.name) != clean or file.read_bytes() != experiment:
        raise ValueError("Unexpected result")
    return len(clean)


def demo(zh):
    # This entry point is a single-process CLI. Isolate Git hooks, user config,
    # an inherited alternate index and any enclosing repository during the demo.
    saved = {k: v for k, v in os.environ.items() if k.upper().startswith("GIT_")}
    try:
        for key in saved:
            del os.environ[key]
        os.environ.update(
            GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1"
        )
        with tempfile.TemporaryDirectory(prefix="notebook-demo-") as place:
            size = try_review(Path(place).resolve())
    except (stage.StageError, OSError, ValueError) as exc:
        msg = (
            "演示需要 Git 和可写的临时目录。"
            if zh
            else ("The example failed. Check Git, the four example files and temporary storage.")
        )
        print(msg, file=sys.stderr)
        if isinstance(exc, stage.StageError):
            print(str(exc), file=sys.stderr)
        return 2
    finally:
        for key in ("GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_GLOBAL", "GIT_ATTR_NOSYSTEM"):
            os.environ.pop(key, None)
        os.environ.update(saved)
    if zh:
        print(f"两个清理版都是 {size:,} 字节，系数却分别为 2 和 3。")
        print("重新暂存 gain = 3 后，旧记录核对失败，暂存内容未变。")
        print("恢复已核对的版本后，暂存区保留 gain = 2，本地文件仍为 gain = 3。")
        print("已删除演示用的临时仓库。")
    else:
        print(f"Both clean files have {size:,} bytes. The gain is 2 in one and 3 in the other.")
        print("Staged gain = 3. The previous review failed its check. The index stayed intact.")
        print(
            "After restoring the reviewed input, the index has gain = 2. The local file keeps gain = 3."
        )
        print("Removed the temporary repository.")
    return 0


def main(argv):
    if argv and argv[0] in ("clean", "stage"):
        command = notebook_clean if argv[0] == "clean" else stage
        # Keep argparse's usage line copyable when running a subcommand.
        original = sys.argv[0]
        sys.argv[0] += " " + argv[0]
        try:
            return command.main(argv[1:])
        finally:
            sys.argv[0] = original
    parser = argparse.ArgumentParser(
        description="Clean notebook outputs without running cells. Use clean -h or stage -h for details.",
        allow_abbrev=False,
    )
    modes = parser.add_subparsers(dest="command", required=True)
    modes.add_parser("clean", help="write a clean copy or check notebook files")
    modes.add_parser("stage", help="inspect, review or update notebooks in the Git index")
    trial = modes.add_parser("demo", help="try the review check in a temporary Git repository")
    trial.add_argument("--zh", action="store_true", help="show the example in Chinese")
    args = parser.parse_args(argv)
    return demo(args.zh)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
