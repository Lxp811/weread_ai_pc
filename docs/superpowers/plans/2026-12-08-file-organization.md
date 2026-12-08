# 文件管理规范化 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 落盘未提交的知识卡片功能，然后把图标截图归入 `assets/`、启动打包脚本归入 `scripts/`，同步更新全部引用并验证。

**Architecture:** 两次提交把功能改动与文件挪动分开。移动用 `git mv` 保历史；bat 是 GBK 编码，只能字节级替换；打包脚本挪位后以仓库根为工作目录基准。所有引用是纯路径替换，用离线自测 + 真实打包验证。

**Tech Stack:** git、Python（字节替换/自测）、PyInstaller（打包验证）。

**Spec:** `docs/superpowers/specs/2026-12-08-file-organization-design.md`

## Global Constraints

- bat 文件保持 GBK 编码：只做字节级替换，禁止用文本工具读改写整个文件。
- 移动一律 `git mv`，不用普通 mv/cp。
- 打包脚本（`scripts/打包exe.ps1`）的所有相对路径以**仓库根**为基准。
- 提交历史：Task 1 只含功能落盘，Task 3 的提交只含移动+引用+本设计与计划文档。
- 不改 `.gitignore`、不动 `%APPDATA%\WereadHelper`、不拆 `weread_helper.py`、不新增依赖。
- 提交信息用中文，结尾加 `Co-Authored-By: Claude Code <noreply@anthropic.com>`。
- Python 调用：优先 `%USERPROFILE%\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe`，没有则 `python`（需装 Pillow）。

## Review Focus

1. **bat 被 UTF-8 重写导致 GBK 乱码、双击失效** — 期望：编辑后 bat 仍能 GBK 解码、title 行中文正常。验证在 Task 3 的 GBK 完整性检查。
2. **ps1 从 scripts/ 运行后相对路径失准，打包失败或产物落错位置** — 期望：`打包exe.ps1` 在仓库根任意位置都能跑，产物进 `dist\`。验证在 Task 3 的真实打包。
3. **文档残留旧路径误导使用者** — 期望：README/使用说明/代码中零残留旧裸路径。验证在 Task 2 的引用清查。
4. **提交混入不该进的文件（设计文档混进功能提交、打包产物混进 git）** — 期望：两次提交各自内容干净，最终 `git status` 完全干净。验证在 Task 1/Task 3 的 git status 检查。
5. **tests/ 内脚本的相对路径假设被破坏** — 期望：`mock_e2e.py` 离线自测全绿。验证在 Task 3 的自测步骤。

---

### Task 1: 落盘知识卡片功能（提交 1）

**Files:**
- Modify (staged & committed): `weread_helper.py`, `tests/mock_e2e.py`, `tests/knowledge_experiment.py`, `tests/knowledge_probe.json`, `tests/qa_regression.json`, `tests/selfcheck_experiment.py`, `README.md`, `使用说明.md`, `docs/superpowers/plans/2026-11-12-record-wrong-answer.md`, `docs/superpowers/plans/2026-12-08-knowledge-cards.md`, `docs/superpowers/specs/2026-11-12-record-wrong-answer-design.md`, `docs/superpowers/specs/2026-12-08-knowledge-cards-design.md`

**Interfaces:**
- Produces: 干净的功能基线（后续 Task 2 的路径替换 diff 只含整理改动，不混功能改动）。

- [ ] **Step 1: 核对工作区与预期一致**

Run: `git status --short`
Expected: 恰好 4 个 `M`（README.md、tests/mock_e2e.py、weread_helper.py、使用说明.md）+ 5 个 `??`（docs/、tests/knowledge_experiment.py、tests/knowledge_probe.json、tests/qa_regression.json、tests/selfcheck_experiment.py）。若不一致，停下向用户报告。

- [ ] **Step 2: 按显式清单暂存（不含本计划与文件整理设计文档）**

```bash
git add weread_helper.py tests/mock_e2e.py tests/knowledge_experiment.py \
  tests/knowledge_probe.json tests/qa_regression.json tests/selfcheck_experiment.py \
  README.md 使用说明.md \
  docs/superpowers/plans/2026-11-12-record-wrong-answer.md \
  docs/superpowers/plans/2026-12-08-knowledge-cards.md \
  docs/superpowers/specs/2026-11-12-record-wrong-answer-design.md \
  docs/superpowers/specs/2026-12-08-knowledge-cards-design.md
```

- [ ] **Step 3: 提交功能落盘**

```bash
git commit -m "知识卡片注入：记错题生成卡片，判断时按关键词命中（v1.4.2）" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

- [ ] **Step 4: 确认剩余未跟踪只有设计与计划文档**

Run: `git status --short`
Expected: 仅 `?? docs/superpowers/specs/2026-12-08-file-organization-design.md` 和 `?? docs/superpowers/plans/2026-12-08-file-organization.md`。

---

### Task 2: 移动文件并更新全部引用

**Files:**
- Create (dir): `assets/`, `scripts/`
- Move: `preview_answer.png`、`preview_icon.png`、`preview_idle.png`、`preview_settings.png`、`app.ico` → `assets/`；`调试启动.bat`、`启动答题助手.bat`、`打包exe.ps1` → `scripts/`
- Modify: `README.md`（4 处）、`使用说明.md`（4 处）、`scripts/打包exe.ps1`（4 处）、`scripts/调试启动.bat` + `scripts/启动答题助手.bat`（各 2 处，字节级）、`tests/ui_shot.py`（1 处）

**Interfaces:**
- Produces: 最终路径 `assets/app.ico`、`assets/preview_*.png`、`scripts/启动答题助手.bat`、`scripts/调试启动.bat`、`scripts/打包exe.ps1`；`ui_shot.py` 截图输出到 `assets/`。Task 3 的验证全部建立在这些路径上。

- [ ] **Step 1: git mv 移动 9 个文件**

```bash
mkdir assets scripts
git mv preview_answer.png preview_icon.png preview_idle.png preview_settings.png app.ico assets/
git mv 调试启动.bat 启动答题助手.bat 打包exe.ps1 scripts/
git status --short
```
Expected: 9 条 `R` 重命名记录。

- [ ] **Step 2: 更新 README.md（4 处，Edit 工具逐条）**

注意：下表 old/new 中的 `` ` `` 与 `**` 是**文档原文的一部分**，需原样匹配（第 1、2 行是纯文本/代码块行，不含标记）。

| old_string | new_string |
| --- | --- |
| `![界面](preview_answer.png)` | `![界面](assets/preview_answer.png)` |
| `.\启动答题助手.bat` | `.\scripts\启动答题助手.bat` |
| ``1. 双击 `启动答题助手.bat`（想看报错用 `调试启动.bat`）`` | ``1. 双击 `scripts\启动答题助手.bat`（想看报错用 `scripts\调试启动.bat`）`` |
| ``**需要时运行 `打包exe.ps1` 重新生成**`` | ``**需要时运行 `scripts\打包exe.ps1` 重新生成**`` |

- [ ] **Step 3: 更新 使用说明.md（4 处）**

| old_string | new_string |
| --- | --- |
| `![界面](preview_answer.png)` | `![界面](assets/preview_answer.png)` |
| `` `打包exe.ps1`（或在项目目录执行 `pyinstaller --noconfirm --onefile --windowed --name "微信读书答题助手" --icon app.ico weread_helper.py`）。`` | `` `scripts\打包exe.ps1`（或在项目目录执行 `pyinstaller --noconfirm --onefile --windowed --name "微信读书答题助手" --icon assets\app.ico weread_helper.py`）。`` |
| `1. 双击 **启动答题助手.bat**（没反应或想看报错就双击 **调试启动.bat**）。` | `1. 双击 **scripts\启动答题助手.bat**（没反应或想看报错就双击 **scripts\调试启动.bat**）。` |
| 文件清单整块（`## 文件` 下的代码块，从 `weread_pc/` 行到 `└─ preview_*.png           界面预览` 行） | 见下方新清单 |

新清单全文：

    weread_pc/
    ├─ weread_helper.py        主程序（单文件）
    ├─ requirements.txt        pillow
    ├─ README.md / 使用说明.md  说明文档
    ├─ assets/
    │  ├─ app.ico              打包 exe 用的图标
    │  └─ preview_*.png        界面预览（tests/ui_shot.py 生成到 assets/）
    ├─ scripts/
    │  ├─ 启动答题助手.bat      双击运行（无控制台）
    │  ├─ 调试启动.bat          带控制台，出错时看报错
    │  └─ 打包exe.ps1          重新打包 exe（产物进 dist\）
    ├─ tests/
    │  ├─ mock_e2e.py          离线自测：本地模拟 DeepSeek，跑通三阶段 + 界面 + 框选
    │  ├─ ui_shot.py           开发用：给界面截图
    │  ├─ qa_regression.json   判断层回归集：24 道真实日志题 + 10 道补充推理题
    │  ├─ selfcheck_experiment.py  判断方式对比实验（真实调用，会花钱）
    │  ├─ knowledge_experiment.py  知识卡片注入实验（真实调用，会花钱）
    │  └─ knowledge_probe.json     知识卡片探针实验的探针题数据
    └─ docs/superpowers/       功能设计文档与实施计划

- [ ] **Step 4: 更新 scripts/打包exe.ps1（4 处，Edit 工具）**

| old_string | new_string |
| --- | --- |
| `# 用法：在 weread_pc 目录下执行  powershell -ExecutionPolicy Bypass -File .\打包exe.ps1` | `# 用法：在 weread_pc 目录下执行  powershell -ExecutionPolicy Bypass -File .\scripts\打包exe.ps1` |
| `Set-Location $PSScriptRoot` | `Set-Location (Join-Path $PSScriptRoot "..")` |
| `--icon "app.ico"` （出现 2 次，replace_all） | `--icon "assets\app.ico"` |

- [ ] **Step 5: 字节级更新两个 bat（保 GBK）**

在仓库根用 Bash 运行（heredoc 内纯 ASCII，glob 避开中文文件名）：

```bash
PY="$HOME/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/python.exe"
[ -x "$PY" ] || PY=python
"$PY" - <<'EOF'
from pathlib import Path
pairs = [
    ('cd /d "%~dp0"', 'cd /d "%~dp0.."'),
    ('"%~dp0weread_helper.py"', '"%~dp0..\\weread_helper.py"'),
]
for p in sorted(Path('scripts').glob('*.bat')):
    b = p.read_bytes()
    for old, new in pairs:
        n = b.count(old.encode('ascii'))
        assert n == 1, (p.name, old, n)
        b = b.replace(old.encode('ascii'), new.encode('ascii'))
    p.write_bytes(b)
    print('updated:', p.name)
EOF
```
Expected: 恰好打印 `updated: 启动答题助手.bat` 和 `updated: 调试启动.bat` 各一行（顺序按 sort）。断言失败即停：说明 bat 内容与预期不符，禁止盲改。

- [ ] **Step 6: 更新 tests/ui_shot.py 截图输出目录**

| old_string | new_string |
| --- | --- |
| `        path = Path(__file__).resolve().parent.parent / name` | `        path = Path(__file__).resolve().parent.parent / "assets" / name` |

- [ ] **Step 7: 引用清查——全项目零旧裸路径**

```bash
grep -rnE '(preview_[a-z]+\.png|app\.ico|打包exe\.ps1|启动答题助手\.bat|调试启动\.bat)' \
  --include='*.md' --include='*.py' --include='*.ps1' . \
  | grep -v '.build' | grep -v '__pycache__' | grep -v 'docs/superpowers/'
```
Expected: 每一条命中都含 `assets/` 或 `scripts\`（或 `assets\app.ico`）。docs/superpowers/ 里是本次整理的设计与历史记录，允许出现裸名。有裸路径残留 → 回到对应 Step 补改。

---

### Task 3: 验证并提交（提交 2）

**Files:**
- Modify (staged & committed): Task 2 的全部产物 + `docs/superpowers/specs/2026-12-08-file-organization-design.md` + `docs/superpowers/plans/2026-12-08-file-organization.md`

**Interfaces:**
- Consumes: Task 2 的最终路径与已改文件。
- Produces: 干净的 git 工作区与可复核的整理提交。

- [ ] **Step 1: 离线自测（不联网、不花钱）**

```powershell
$py = "$env:USERPROFILE\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"; if (-not (Test-Path $py)) { $py = "python" }
$env:PYTHONIOENCODING='utf-8'; & $py -B tests\mock_e2e.py
```
Expected: 末尾打印 `全部通过`，退出码 0。

- [ ] **Step 2: bat GBK 完整性检查**

```powershell
foreach ($f in 'scripts\调试启动.bat','scripts\启动答题助手.bat') {
  $t = [System.Text.Encoding]::GetEncoding('GB18030').GetString([System.IO.File]::ReadAllBytes((Resolve-Path $f)))
  "{0} => title正常? {1}; 新路径? {2}" -f $f, ($t -match '微信读书答题助手'), ($t -match '%~dp0\.\.\\weread_helper\.py')
}
```
Expected: 两行都显示 `title正常? True; 新路径? True`。（旧版 title 行内容本就含「微信读书答题助手」字样，能 GBK 解码且匹配即说明没被 UTF-8 重写。）

- [ ] **Step 3: 目录内容核对**

Run: `ls assets scripts`（或 `Get-ChildItem assets, scripts`）
Expected: `assets/` 恰 5 个文件（4 张 preview_*.png + app.ico）；`scripts/` 恰 3 个文件（2 个 bat + 打包exe.ps1）。

- [ ] **Step 4: 真实打包验证（联网升级 PyInstaller，约 2–5 分钟）**

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\打包exe.ps1
```
Expected: 末行 `完成。产物在 dist\`，且 `dist\` 下 exe/zip 的时间戳为今天。失败 → 修 `打包exe.ps1` 路径后重跑，不得跳过。

- [ ] **Step 5: 提交整理（含设计与计划文档）**

```bash
git add assets scripts README.md 使用说明.md tests/ui_shot.py \
  docs/superpowers/specs/2026-12-08-file-organization-design.md \
  docs/superpowers/plans/2026-12-08-file-organization.md
git commit -m "文件管理规范化：图标截图归 assets/，启动打包脚本归 scripts/，同步更新引用" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

- [ ] **Step 6: 终态确认**

Run: `git status --short && git log --oneline -3`
Expected: `git status` 完全干净（无输出）；log 顶部两条为「文件管理规范化…」和「知识卡片注入…」。
