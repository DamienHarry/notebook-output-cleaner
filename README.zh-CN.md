# Notebook Output Cleaner

**让 Git 提交的笔记本只保留需要的内容，本地照常查看图表和运行结果。** 可以另存清理版，也可以只处理已经暂存的版本，保留磁盘上的后续修改。

[English](README.md) · [试用可视化核对](https://damienharry.github.io/ipynb-diff-desk/#clean) · [下载源码](https://github.com/DamienHarry/notebook-output-cleaner/archive/refs/heads/main.zip) · [查看测试](https://github.com/DamienHarry/notebook-output-cleaner/actions/workflows/verify.yml)

## 两个清理版一样大，提交哪一个？

你暂存了传感器校准代码 `gain = 2`，随后在本地把系数改成了 `3` 做实验。此时若直接清理磁盘文件并重新暂存，实验也会被提交。两份清理版恰好都是 **1,369 字节**。

| 版本 | 第 2 个单元格 | 输出块 | 字节 |
| --- | --- | ---: | ---: |
| [暂存区快照](examples/staged.ipynb) | `gain = 2` | 2 | 2,177 |
| [本地工作文件](examples/working.ipynb) | `gain = 3` | 2 | 2,179 |
| [期望提交的清理版](examples/clean.ipynb) | `gain = 2` | 0 | 1,369 |
| [误用工作文件的清理版](examples/wrong-clean.ipynb) | `gain = 3` | 0 | 1,369 |

[点开 Notebook Diff Desk 找出这个数字](https://damienharry.github.io/ipynb-diff-desk/#clean)。也可下载整个仓库，在项目根目录用 Python 3.8+ 和 Git 运行下面的演示。测试会在临时仓库里完成暂存、预览、清理和提交，再核对实际提交内容及磁盘上的文件。当前仓库的暂存区不受影响。

```sh
python -B -m unittest -v test_staged.IndexTests.test_example_preview_apply_and_commit_use_only_the_staged_version
```

## 另存一份干净的笔记本

单文件模式只需要 [notebook_clean.py](notebook_clean.py) 和 Python 标准库，无需安装 Jupyter 或 Git。下载整个仓库即可使用示例文件。

```sh
python notebook_clean.py examples/staged.ipynb --preserve -o review.ipynb --summary
python notebook_clean.py --check --preserve review.ipynb
```

第一条命令创建新文件，处理 3 个代码单元格、移除 2 个输出块，减少 808 字节。第二条命令返回 0。`-o` 拒绝覆盖现有文件。省略时写入标准输出。输入 `-` 表示从标准输入读取一次。命令行重定向可能在 Python 启动前截断文件，另存时建议使用 `-o`。

| 选项 | 行为 |
| --- | --- |
| `--preserve` | 仅处理目标字段和相邻分隔符。保留其他部分的 UTF-8 字节，包括文件头标记、CRLF、转义、末尾空白、小数写法和键顺序。 |
| 默认写出方式 | 整体重新排版，缩进一个空格，末尾加换行。数字使用 Python 常规 JSON 转换。 |
| `--summary` | 将 JSON 统计写入标准错误。批量检查时包含各文件路径和是否需要清理。 |

## 只清理 Git 已暂存的版本

将 [staged_notebooks.py](staged_notebooks.py) 和 `notebook_clean.py` 放在一起。使用 Git 2.30+，在可信、所需对象已在本地的 Git 工作区中操作。将下文 `/tools/` 替换成脚本所在目录。暂存区模式始终保留原有格式。

**第一步，检查暂存区。** 默认只读。未跟踪、已删除、尚未暂存的修改和无暂存变化的文件都不参与。

```sh
python /tools/staged_notebooks.py --check --json
```

**第二步，按需预览。** 指定工作区以外、父目录已存在的新私有目录。只为需要清理的文件生成编号副本，例如 `001-staged.ipynb` 和 `001-clean.ipynb`。两者都可能包含敏感内容，请妥善保管。目录权限受操作系统影响。

```sh
python /tools/staged_notebooks.py --preview ../private-notebook-review
```

**第三步，更新暂存区并检查提交内容。** 应用时会重新读取当前暂存区。若预览后又暂存了内容，请重新预览。操作期间避免其他程序并发修改暂存区。

```sh
python /tools/staged_notebooks.py --apply
python /tools/staged_notebooks.py --check
git diff --cached
```

核对后用普通的 `git commit` 提交。**再次 `git add`、运行 `git commit -a` 或点「全部暂存」，都可能把输出和后续实验重新带进提交。** 清理后工作区仍显示有改动是正常现象。如果暂存的改动仅涉及执行状态，清理后该文件可能从暂存差异中消失。

### Git 模式如何保护已有修改

- 从暂存区读取新增、修改或类型变化的普通 `.ipynb` 文件，重命名读取新路径。支持独立暂存区，磁盘文件已移走也能检查。整个过程不写工作文件。
- 遇到冲突、非普通文件、无效 JSON 或不支持的笔记本会停止。Git LFS 指针无法作为笔记本清理。最多 256 份，单份不超过 16 MiB，合计不超过 64 MiB。解析和生成补丁还需额外内存。
- 先校验整批文件、试应用完整补丁并再次检查暂存内容，再用一次 `git apply --cached` 更新。随后重新读取文件模式和字节，逐份核对。工具不执行 `git add`，也不更改 Git 配置。
- 报错后先运行 `git diff --cached` 检查再重试。更新后核验失败时暂存区可能已有变化。其他进程也可能在两条命令之间改动暂存区。
- 默认按 Git 路径的字节顺序编号。私下核对可加 `--names` 查看文件名。`--json` 输出 `notebook-stage/1` 格式的数量和字节统计。成功应用后，统计仍描述本次处理前的内容。

## 提交前或持续集成中检查

在本地提交钩子中可运行 `python /tools/staged_notebooks.py --check`。使用可信脚本路径。CI 新检出的仓库通常没有暂存改动，建议显式检查文件。

```sh
python notebook_clean.py --check --preserve --summary lesson.ipynb demo.ipynb
git show :lesson.ipynb | python notebook_clean.py --check --preserve -
```

| 退出码 | 检查模式 | Git 预览或应用 |
| ---: | --- | --- |
| 0 | 无需清理或没有选中文件 | 已完成 |
| 1 | 至少一份需要清理 | — |
| 2 | 参数、输入或 Git 错误 | 检查错误提示和暂存区 |

单文件写出模式遇到读写错误返回 1。批量检查会读取全部输入，遇到错误时优先返回 2。文件模式的诊断可能记录路径。

## 哪些内容会被保留

代码单元格的 `outputs` 清为空数组，`execution_count` 设为 `null`，移除代码单元格的 `metadata.execution` 和笔记本的 `metadata.widgets`。缺失的输出或计数字段会补齐。保留格式模式下，再清理一次的文件逐字节相同。工具还会用另一套基于对象的处理逻辑核对结果。

源码、Markdown、原始单元格、ID、标签、**附件**和其他元数据仍然保留。分享前请检查其中的敏感内容。脚本不会执行笔记本代码。请只在笔记本客户端打开可信来源的文件。

支持 UTF-8 编码的 [nbformat 4](https://nbformat.readthedocs.io/en/latest/format_description.html) JSON，拒绝重复键与非标准数值常量。保留格式模式接受代码、Markdown 和原始单元格，源码须为字符串或字符串数组，元数据如存在须为对象。校验范围限于相关结构和字段。

## 开发与测试

```sh
python -B -m unittest -v
```

Git 测试使用临时仓库，找不到 Git 时跳过。[示例生成器](examples/create.py) 可重建四份示例，包含 Markdown 附件和高精度小数。[Notebook Diff Desk](https://github.com/DamienHarry/ipynb-diff-desk) 提供独立实现的离线网页和 Node.js 核对工具。

[MIT 许可证](LICENSE) · [更多工具](https://damienharry.github.io/DamienHarry/tools.html)
