# 文件管理规范化 设计（2026-12-08）

## 意图与原因

接下来要调试程序，先把项目文件管理和 git 状态理干净：上次「知识卡片」功能（v1.4.2）
改完未提交，工作区混着功能改动、未跟踪的测试文件和 docs/；根目录堆了 9 个非代码文件。
先落盘、再归类，之后调试的每处改动都能在干净的 diff 里看清。

## 目标 / 非目标 / 反目标

- **目标**：git 工作区干净、历史清晰；根目录只剩主程序、两份文档、requirements.txt
  和四个目录（tests/ docs/ assets/ scripts/）；所有引用同步更新、自测通过。
- **非目标**：不拆分 weread_helper.py（2042 行单文件，调试阶段单文件更好定位）；
  不改 .gitignore 规则（已正确覆盖 .build/ dist/ __pycache__/ config.json）；
  不动运行时数据目录（%APPDATA%\WereadHelper）。
- **反目标**：为归类而破坏双击 bat 的可用性；提交历史里功能改动和文件挪动混在一起。

## 方案对比

- **A 只理 git**：提交未跟踪文件、更新文档清单，不挪文件。零路径风险，但根目录依旧乱。
- **B 归类整理（选定）**：A + 图片图标进 assets/、启动打包脚本进 scripts/。
  改动面是纯路径替换，可用离线自测和打包验证，收益是根目录长期干净。
- **C 代码模块化**：拆 weread_helper.py 为包。调试前做这个只会放大风险，排除。

## 设计

### 1. 提交已有功能（整理前先落盘）

一次提交包含知识卡片功能的全部产物：`weread_helper.py`、`tests/mock_e2e.py`、
`tests/knowledge_experiment.py`、`tests/knowledge_probe.json`、`tests/qa_regression.json`、
`tests/selfcheck_experiment.py`、`docs/`、`README.md`、`使用说明.md`。

### 2. 移动文件（git mv，保留历史）

```
preview_*.png (4张)  → assets/
app.ico              → assets/
调试启动.bat          → scripts/
启动答题助手.bat      → scripts/
打包exe.ps1          → scripts/
```

### 3. 同步更新引用（共 8 处）

| 文件 | 改动 |
| --- | --- |
| `README.md:9` | 图片引用 → `assets/preview_answer.png` |
| `使用说明.md:7` | 同上 |
| `使用说明.md:132` | pyinstaller 命令示例里 `app.ico` → `assets\app.ico` |
| `使用说明.md:317-328` | 文件清单重写：补 3 个缺失的 tests 文件、docs/、assets/、scripts/ |
| `打包exe.ps1` | `--icon` 两处 → `assets\app.ico`；工作目录从 `$PSScriptRoot` 改为仓库根（脚本挪了位置），PyInstaller/zip 的相对路径保持以根为基准 |
| `调试启动.bat` | `%~dp0weread_helper.py` → `%~dp0..\weread_helper.py` |
| `启动答题助手.bat` | 同上 |
| `tests/ui_shot.py:31` | 输出目录 `parent.parent` → `parent.parent / "assets"` |

### 4. 第二次提交

文件移动 + 引用更新 + 本设计文档与实施计划，一个提交，方便回看和整体回滚。

## 留给实施者的

- bat 文件是 GBK 编码（中文 Windows cmd 的正常做法），编辑时保持 GBK，不要转 UTF-8。
- 打包验证需要跑一次 `scripts\打包exe.ps1`（PyInstaller 已装过，.build/ 里有痕迹）。
- 调试启动.bat 不做自动运行验证（会弹 GUI），靠路径核对。
