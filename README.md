# Notebook Output Cleaner

A dependency-free Python CLI for clearing Jupyter outputs, execution counts, timing metadata and saved widget state. 清理 Jupyter 笔记本的输出与执行状态，保留源代码和 Markdown 附件。

## Quick start

Download `notebook_clean.py` and run it with Python 3.8 or newer.

```sh
python notebook_clean.py lesson.ipynb -o lesson-clean.ipynb --summary
python notebook_clean.py lesson.ipynb > exported.ipynb
python -m unittest -v test_notebook_clean
```

The first command creates a new output file and reports counts to standard error. The tool refuses to overwrite an existing path passed with `-o`. Use different filenames when redirecting through a shell, which opens the target before Python starts.

## What is preserved

The input file is read as UTF-8 (with or without a byte-order mark). Code sources, cell IDs, tags, Markdown attachments, raw cells and other metadata pass through. It supports nbformat 4. Cleaning is idempotent. Code, Markdown, attachments and custom metadata can still contain sensitive content, so review them before sharing a notebook.

## License

[MIT](./LICENSE).

## Check notebooks before a commit

Use Python 3.8+ in CI or a local Git hook. Checking compares the parsed notebook with the cleaned copy, so a formatting-only difference is harmless. The command reads every input, writes diagnostics to stderr and never modifies files.

```sh
python notebook_clean.py --check --summary lesson.ipynb demo.ipynb
git show :lesson.ipynb | python notebook_clean.py --check -
python -m unittest -v
```

| Exit code with `--check` | Meaning |
| --- | --- |
| 0 | All inputs already clean |
| 1 | At least one notebook would change |
| 2 | Read or validation error, even if another input needs cleaning |

`-` reads UTF-8 from stdin once. Use `--summary` for counts, paths and a per-file `changed` flag. Errors and paths may appear in build logs. Duplicate JSON keys and nonstandard numeric constants are rejected. Use strings for high-precision decimal data. The tool checks the fields used for cleaning and does not validate the entire Jupyter schema.

**在提交前检查笔记本**　用 `python notebook_clean.py --check a.ipynb b.ipynb` 批量检查。退出码 0 表示干净，1 表示需要清理，2 表示读取或格式错误。只检查时不会改动原文件。清理后可用 [Notebook Diff Desk](https://damienharry.github.io/ipynb-diff-desk/) 核对源码。
