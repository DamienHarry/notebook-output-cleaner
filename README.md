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
