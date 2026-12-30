# Notebook Output Cleaner

**Commit a clean notebook and keep your local results.** Strip execution state from a new copy or from the version already staged in Git. Keep uncommitted edits, plots and outputs in your working file.

[**Download Python app · v0.1.0**](https://github.com/DamienHarry/notebook-output-cleaner/releases/download/v0.1.0/notebook-clean.pyz) · [First run](#run-one-python-file) · [中文说明](README.zh-CN.md) · [Try the visual check](https://damienharry.github.io/ipynb-diff-desk/#clean) · [Download source](https://github.com/DamienHarry/notebook-output-cleaner/archive/refs/heads/main.zip) · [Tests](https://github.com/DamienHarry/notebook-output-cleaner/actions/workflows/verify.yml)

## Two clean copies, one wrong digit

You staged a sensor calibration with `gain = 2`. Then you tried `gain = 3` locally. Cleaning the file on disk and staging it again would silently include the experiment. Both possible clean files are **1,369 bytes**.

| Version | Cell 2 | Bytes |
| --- | --- | ---: |
| [Staged](examples/staged.ipynb) | `gain = 2` | 2,177 |
| [Local](examples/working.ipynb) | `gain = 3` | 2,179 |
| [Clean staged](examples/clean.ipynb) | `gain = 2` | 1,369 |
| [Clean local](examples/wrong-clean.ipynb) | `gain = 3` | 1,369 |

Both clean files drop two saved outputs. Only the staged version keeps the intended code. [Save a review](#clean-only-the-staged-version) before continuing. If someone stages the experiment in the meantime, `--apply-reviewed` stops before changing any notebook.

[Find the changed digit in Notebook Diff Desk](https://damienharry.github.io/ipynb-diff-desk/#clean). Or run the example with Python 3.8+ and Git in a disposable repository. This test stages, previews, cleans and commits the fixture in a temporary directory. It checks the actual commit and the untouched working file.

```sh
python -B -m unittest -v test_staged.IndexTests.test_example_preview_apply_and_commit_use_only_the_staged_version
```

## Run one Python file

[Save `notebook-clean.pyz`](https://github.com/DamienHarry/notebook-output-cleaner/releases/download/v0.1.0/notebook-clean.pyz) and use Python 3.8+. It needs no installed packages. The file contains both commands, the MIT license and the four example notebooks. The demo and the Git command require Git 2.30+.

```sh
python notebook-clean.pyz demo
```

The demo uses a temporary Git repository and the four examples above. It checks that the old review fails when a different notebook is staged, then restores the reviewed input and verifies both the index and the local copy. It does not execute cells.

- `python notebook-clean.pyz clean --help` shows the same file options as `python notebook_clean.py`.
- `python notebook-clean.pyz stage --help` shows the same Git options as `python staged_notebooks.py`. Use the full path to the download when you run it from another repository.

[Release notes and SHA-256](https://github.com/DamienHarry/notebook-output-cleaner/releases/tag/v0.1.0) · [Matching source](https://github.com/DamienHarry/notebook-output-cleaner/tree/v0.1.0)

From a trusted checkout of the matching tag, `python build_zipapp.py --check notebook-clean.pyz` verifies the entire download without running it. To build your own copy, use `python build_zipapp.py --out notebook-clean.pyz`. Choose a new filename if you already have the file.

## Clean a single file

Download [notebook_clean.py](notebook_clean.py). It uses the Python standard library. No Jupyter installation, Git or running kernel is required.

```sh
python notebook_clean.py examples/staged.ipynb --preserve -o review.ipynb --summary
python notebook_clean.py --check --preserve review.ipynb
```

The first command writes a new notebook and reports three changed code cells, two output blocks and 808 fewer bytes. The second exits 0. With `-o` the destination must be new. The default destination is stdout. Use `-` once for stdin. Shell redirection can truncate a file before Python starts, so use `-o` for new files.

| Setting | When to use it |
| --- | --- |
| `--preserve` | Keep original UTF-8 bytes outside the edited fields and their separators. This includes a leading BOM, CRLF, escapes, trailing whitespace, decimal spelling and key order. |
| Default | Reformat the complete JSON with one-space indentation and a trailing newline. Numeric values follow Python’s ordinary JSON conversion. |
| `--summary` | Write JSON statistics to stderr. File checks include each path and change status. |

## Clean only the staged version

Keep [staged_notebooks.py](staged_notebooks.py) and `notebook_clean.py` together. Use Git 2.30+ in a trusted, locally available worktree. From the repository you want to inspect, replace `/tools/` with the directory holding the scripts. This mode always preserves formatting.

**1. Inspect the index.** The default operation is a read-only check. Untracked files, deletions, unstaged edits and unchanged tracked notebooks are outside the selection.

```sh
python /tools/staged_notebooks.py --check --json
```

**2. Save a review.** Choose a new private directory outside the worktree. Its parent must exist. Compare each numbered pair, such as `001-staged.ipynb` and `001-clean.ipynb`. Both copies may contain private information. Open them read-only. A notebook editor can change JSON on save.

```sh
python /tools/staged_notebooks.py --save-review ../private-notebook-review
python /tools/staged_notebooks.py --check-review ../private-notebook-review
```

**3. Apply what you reviewed.** The tool reads the index again, recalculates the clean copies and checks every file before updating Git. Pause other staging operations and inspect the diff afterwards.

```sh
python /tools/staged_notebooks.py --apply-reviewed ../private-notebook-review
python /tools/staged_notebooks.py --check
git diff --cached
```

Use a plain `git commit` after review. **`git add`, `git commit -a` and GUI “stage all” commands can put the local outputs and later edits back into the commit.** A working-tree change after cleaning is expected. If only execution state differed, the notebook may disappear from the staged diff.

### What makes a review stale?

| After saving the review | Result |
| --- | --- |
| Edit the working file or stage an unrelated text file | Still matches |
| Stage a new notebook, even one that is clean | Stop |
| Rename a staged notebook or change its executable bit | Stop |
| Run against another index or worktree path | Stop |
| Change, add or remove a reviewed notebook copy | Stop |

`--check-review` verifies the match without applying it. A matching review can contain outputs that still need removal. Use `--check` to test cleanliness. To recover from a mismatch, inspect the staged diff and save a new review in a fresh directory.

Each review includes `review.stamp`, a SHA-256 digest covering the worktree and index paths, every selected path and mode, and the exact input and output bytes. Only notebooks that need cleaning get file pairs. The cleaner compares those pairs byte for byte and constructs its Git patch exclusively from the current staged content. The stamp can detect accidental drift. Anyone with write access can replace the review. Keep the directory private and use a trusted checkout.

For a simple preview without a stamp, use `--preview NEW_DIR`. For an immediate update of the current selection, use `--apply`. These two commands are independent. Plain `--apply` does not check an earlier preview.

### What the Git command checks

- Reads the staged Git blobs for added, modified and type-changed regular `.ipynb` files, including renamed destinations, even if a file is missing on disk. It respects an alternate index. The working notebook stays untouched.
- Stops for conflicts, non-regular notebook entries, invalid JSON or unsupported notebooks, including LFS pointer text. Limits are 256 selected notebooks, 16 MiB per file and 64 MiB combined. Allow additional memory for parsing and the in-memory patch.
- Validates every selected notebook, checks the full patch against the index, checks for changes in the selection, then calls `git apply --cached` once for the update. It re-reads each selected mode and blob to confirm the result. The tool never calls `git add` or changes Git configuration.
- If Git reports a problem, inspect `git diff --cached` before retrying. A verification error **after** the update means the index may already have changed. A separate process can modify the index between commands.
- Default reports identify files by number in Git path byte order. Add `--names` only for private use. `--json` returns counts and byte sizes under `notebook-stage/1`. Summary counts describe the inputs, even after a successful apply.

## Check notebooks before a commit

For a local hook, run `python /tools/staged_notebooks.py --check` using a trusted script path. For CI, a fresh checkout often has no staged changes. Check the files explicitly instead.

```sh
python notebook_clean.py --check --preserve --summary lesson.ipynb demo.ipynb
git show :lesson.ipynb | python notebook_clean.py --check --preserve -
```

- **0** means the cleanliness check found nothing to remove, or the requested preview, review check or update succeeded.
- **1** in check mode means at least one notebook needs cleaning.
- **2** means a stale or incomplete review, a usage error, an input error or a Git error. Inspect the diagnostic and the index.

The single-file writing command uses 1 for a read or write failure. Batch checks read every input and give errors priority. Paths appear in file-mode diagnostics.

## What stays in the notebook

The cleaner clears code-cell `outputs`, resets `execution_count` to `null` and removes code-cell `metadata.execution` and top-level `metadata.widgets`. Missing output and count fields are supplied. Clean inputs are byte-stable in preserve mode. The byte editor verifies its result against a separate object-level transformation.

The source, Markdown, raw cells, IDs, tags, **attachments** and other metadata stay. They may contain sensitive content. Review them before sharing. Only open notebooks from trusted sources in a notebook client. These scripts never run notebook code.

Inputs are UTF-8 [nbformat 4](https://nbformat.readthedocs.io/en/latest/format_description.html) JSON. Duplicate keys and nonstandard numeric constants are rejected. Preserve mode requires code, Markdown or raw cells with string or string-array sources and object metadata when present. The checks cover the edited fields and structure. Use a full Jupyter schema validator for other requirements.

## Development

```sh
python -B -m unittest -v
```

Git tests use disposable repositories and skip if Git is unavailable. [The example generator](examples/create.py) reproduces the four notebooks, including the Markdown attachment and high-precision calibration value. [Notebook Diff Desk](https://github.com/DamienHarry/ipynb-diff-desk) provides an independently implemented, offline browser and Node.js verifier for preserve mode.

[MIT license](LICENSE) · [More tools](https://damienharry.github.io/DamienHarry/tools.html)
