# 记错题按钮 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在答题窗口加一个「记错题」按钮：点开弹窗、点选正确选项、确认后把这道题写进本地纠正表，下次同一题直接命中。

**Architecture:** 一个纯函数 `record_correction()` 负责读写 `corrections.json`（原子写、同 key 覆盖、坏文件先备份），一个界面方法 `record_wrong_answer()` 打开弹窗、`_save_record()` 取选择并调用纯函数。匹配复用现有 `normalize_key()` / `load_corrections()`。

**Tech Stack:** Python 3.10+、tkinter（标准库）、Pillow（仅截图用，本计划不碰）。

**Spec:** `docs/superpowers/specs/2026-11-12-record-wrong-answer-design.md`

## Global Constraints

- 只用标准库 + 已有 Pillow，**不新增依赖**。
- 纠正表路径固定为 `corrections_path()`（即 `APP_DIR / "corrections.json"`），不写别处。
- 原子写：先写 `corrections.json.tmp` 再 `replace`。
- 同 key 判定用现有 `normalize_key()`（去空白与标点、转小写），忽略 `[填空]`。
- 关键字去标点后 **少于 6 字** 抛 `ValueError("题干关键字太短（至少 6 个字），换个更独特的片段")`。
- 不读不写 `config.json`；版本号 1.4.0 → 1.4.1。
- **测试命令**（本会话沙箱不能写项目目录，必须复制到临时目录再跑）：

```powershell
$src='E:\001_program_code\258_Ai_work\weread_pc'; $dst=Join-Path $env:TEMP 'weread_verify'
Remove-Item -Recurse -Force $dst -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path "$dst\tests" -Force | Out-Null
Copy-Item "$src\weread_helper.py","$src\requirements.txt" -Destination $dst
Copy-Item "$src\tests\*" -Destination "$dst\tests"
$py='C:\Users\24207\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
$env:PYTHONIOENCODING='utf-8'; cd $dst; & $py tests\mock_e2e.py
```

- **提交步骤默认跳过**：本会话沙箱不能写 `.git`，用户也没有要求提交；计划里保留提交命令，由用户决定。

## Review Focus

- 纠正表被外部编辑成非法 JSON 时按按钮 → 必须把旧文件改名备份成 `corrections.json.bad-<时间戳>`，再写新文件，不能静默丢数据。
- 题干太短（如 `[填空] 能可贵`）→ 现有 `match_correction()` 会跳过短 key，按钮必须当场拒绝并说清原因，而不是写进一条永远不会命中的条目。
- 弹窗开着时又按了 F8 → 保存的必须是**开窗那一刻**的题，否则会把答案记到另一道题上。
- 选项文字带 `A.` 前缀或全角空格 → 写入前用现有 `clean()` 处理，否则下次匹配不上。
- 同一题记两次（答案改了）→ 必须原位更新，不能出现两条。

---

### Task 1: `record_correction()` 写入函数

**Files:**
- Modify: `weread_pc/weread_helper.py`（放在 `match_correction()` 之后、`Answer` 之前）
- Test: `weread_pc/tests/mock_e2e.py`（在 `main()` 内部加 `t_record_*` 函数，并登记到末尾的用例列表）

**Interfaces:**
- Consumes: `corrections_path() -> Path`、`normalize_key(text) -> str`、`log(msg)`、`clean(text) -> str`（都已在 `weread_helper.py` 内）。
- Produces: `record_correction(question_key: str, answer: str, note: str = "") -> Path`；抛 `ValueError`（key 太短 / answer 为空）、`OSError`（写盘失败）。文件结构 `{"corrections": [{"question": str, "answer": str, "note": str}]}`。

- [ ] **Step 1: 写失败测试**

在 `tests/mock_e2e.py` 的 `main()` 里、`t_correction_file()` 之后加：

```python
    def t_record_correction_new():
        """记一条新错题：写进 corrections.json 并返回路径（顺带去掉首尾空白）。"""
        path = wh.corrections_path()
        path.unlink(missing_ok=True)
        got = wh.record_correction("  唐代设十道作为监察区是始于什么时期  ", " 贞观时期 ")
        assert got == path, (got, path)
        data = json.loads(path.read_text(encoding="utf-8"))
        assert len(data["corrections"]) == 1, data
        item = data["corrections"][0]
        assert item["question"] == "唐代设十道作为监察区是始于什么时期", item
        assert item["answer"] == "贞观时期", item
        assert item["note"].startswith("手动记录"), item
        path.unlink(missing_ok=True)

    def t_record_correction_update():
        """同一个关键字再记一次是更新，不是重复追加（标点不同也算同一条）。"""
        path = wh.corrections_path()
        path.unlink(missing_ok=True)
        wh.record_correction("某一天，北京昼长大于南京昼长？", "教师节")
        wh.record_correction("某一天北京昼长大于南京昼长", "国庆节")
        data = json.loads(path.read_text(encoding="utf-8"))
        assert len(data["corrections"]) == 1, data
        assert data["corrections"][0]["answer"] == "国庆节", data
        path.unlink(missing_ok=True)

    def t_record_correction_bad_file():
        """旧文件写坏了：先备份成 .bad-*，再写新文件。"""
        path = wh.corrections_path()
        path.write_text("{ 这不是 JSON", encoding="utf-8")
        try:
            wh.record_correction("能够使梨和香蕉腐烂的细菌是", "枯草杆菌")
            assert list(path.parent.glob("corrections.json.bad-*")), "坏文件没有备份"
            data = json.loads(path.read_text(encoding="utf-8"))
            assert data["corrections"][0]["answer"] == "枯草杆菌", data
        finally:
            path.unlink(missing_ok=True)
            for stray in path.parent.glob("corrections.json.bad-*"):
                stray.unlink()

    def t_record_correction_short_key():
        """关键字太短会误伤别的题，直接拒绝。"""
        try:
            wh.record_correction("细菌", "枯草杆菌")
        except ValueError as exc:
            assert "6" in str(exc), exc
        else:
            raise AssertionError("太短的关键字应该被拒绝")

    def t_record_correction_hits():
        """记完立刻生效：同一道题不再问判断模型。"""
        path = wh.corrections_path()
        path.unlink(missing_ok=True)
        wh.record_correction("唐代设十道作为监察区是始于什么时期", "贞观时期")
        CALLS.clear()
        MODE["vision"] = ("QUESTION: 唐代设十道作为监察区是始于什么时期？\n"
                          "OPTION1: 开元时期\nOPTION2: 贞观时期")
        try:
            ans = wh.solve(wh.encode_jpeg(make_image()), cfg())
            assert (ans.index, ans.option) == (2, "贞观时期"), (ans.index, ans.option)
            assert ans.corrected is True, ans
            assert [c[0] for c in CALLS] == ["/anthropic/v1/messages"], CALLS
        finally:
            MODE["vision"] = None
            path.unlink(missing_ok=True)
```

并在末尾用例列表里、`("纠正表文件写坏", t_correction_bad_file),` 之后登记：

```python
        ("记错题写入新条目", t_record_correction_new),
        ("记错题同题更新", t_record_correction_update),
        ("记错题旧文件写坏", t_record_correction_bad_file),
        ("记错题关键字太短", t_record_correction_short_key),
        ("记错题立刻生效", t_record_correction_hits),
```

- [ ] **Step 2: 跑测试确认失败**

按 Global Constraints 的命令跑，预期 5 项 FAIL，报 `AttributeError: module 'weread_helper' has no attribute 'record_correction'`。

- [ ] **Step 3: 实现 `record_correction()`**

在 `weread_helper.py` 的 `match_correction()` 之后加入：

```python
def record_correction(question_key: str, answer: str, note: str = "") -> Path:
    """把一条错题写进自定义纠正表（同 key 覆盖），返回文件路径。

    关键字去标点后至少 6 个字，否则 match_correction() 会跳过，写了也没用。
    旧文件解析不了就先改名备份成 corrections.json.bad-<时间戳>，再写新的。
    """
```

实现要点（签名与行为已定，函数体按下面写）：

1. `key = clean(question_key)`；`value = clean(answer)`；`normalize_key(key)` 长度 < 6 → `raise ValueError("题干关键字太短（至少 6 个字），换个更独特的片段")`；`value` 为空 → `raise ValueError("正确选项不能为空")`。
2. `path = corrections_path()`；`path.parent.mkdir(parents=True, exist_ok=True)`。
3. 读旧文件：存在则 `json.loads(path.read_text(encoding="utf-8"))`，`entries = data.get("corrections") if isinstance(data, dict) else data`，只保留 `isinstance(entry, dict)` 的项；`JSONDecodeError`/`OSError` → 把旧文件 `replace` 成 `path.with_name(f"corrections.json.bad-{datetime.now():%Y%m%d-%H%M%S}")`，`entries = []`，并 `log`。
4. 找到 `normalize_key(str(entry.get("question", ""))) == normalize_key(key)` 的条目 → 原位更新 `answer`/`note`（`note` 为空时保留旧 note），`updated = True`；找不到 → `entries.insert(0, {"question": key, "answer": value, "note": note})`。
5. 写盘：`tmp = path.with_suffix(".tmp")`；`tmp.write_text(json.dumps({"corrections": entries}, ensure_ascii=False, indent=2), encoding="utf-8")`；`tmp.replace(path)`。
6. `log(f"记入纠正表{'（更新）' if updated else ''}：{key} -> {value}")`；`return path`。

- [ ] **Step 4: 跑测试确认通过**

同样命令，预期这 5 项 PASS，其余不变。

- [ ] **Step 5: 提交（可选，见 Global Constraints）**

```bash
git add weread_pc/weread_helper.py weread_pc/tests/mock_e2e.py
git commit -m "feat: record wrong answers into corrections table"
```

---

### Task 2: 「记错题」按钮与弹窗

**Files:**
- Modify: `weread_pc/weread_helper.py`（`App._build()` 第二行按钮区；新增 `record_wrong_answer()` 与 `_save_record()`）
- Test: `weread_pc/tests/mock_e2e.py`

**Interfaces:**
- Consumes: Task 1 的 `record_correction(question_key, answer, note="")`；已有的 `self.last_answer`、`self.set_status(text, color)`、`_button(parent, text, command, primary=False)`、常量 `BG/CARD/FIELD/TEXT/MUTED/OK/WARN/ERR/FONT`。
- Produces: `App.record_wrong_answer() -> None`、`App._save_record() -> None`；实例属性 `self.record_answer`（弹窗打开时的 `Answer` 快照）、`self.record_win`（Toplevel）、`self.record_choice`（`tk.IntVar`，选中的序号）、`self.record_key_entry`（`tk.Entry`）。

- [ ] **Step 1: 写失败测试**

在 `tests/mock_e2e.py` 的 `main()` 里加：

```python
    def t_record_button():
        """点「记错题」→ 选正确选项 → 保存，写进纠正表并更新状态栏。"""
        import tkinter as _tk
        path = wh.corrections_path()
        path.unlink(missing_ok=True)
        root = _tk.Tk()
        root.withdraw()
        app = wh.App(root)
        root.update()
        app.last_answer = wh.Answer(
            index=1, count=2, option="开元时期",
            question="唐代设十道作为监察区是始于什么时期？",
            options=["开元时期", "贞观时期"], elapsed=1.9, transcribed="(略)")
        app.record_wrong_answer()
        root.update()
        assert app.record_win.winfo_exists(), "弹窗没打开"
        app.record_choice.set(2)
        app._save_record()
        root.update()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["corrections"][0]["answer"] == "贞观时期", data
        assert "已记入纠正表" in app.status.cget("text"), app.status.cget("text")
        assert not app.record_win.winfo_exists(), "保存后弹窗没关"
        root.destroy()
        path.unlink(missing_ok=True)

    def t_record_uses_snapshot():
        """弹窗开着时又按了 F8：保存的仍是开窗那一刻的题。"""
        import tkinter as _tk
        path = wh.corrections_path()
        path.unlink(missing_ok=True)
        root = _tk.Tk()
        root.withdraw()
        app = wh.App(root)
        root.update()
        first = wh.Answer(index=1, count=2, option="开元时期",
                          question="唐代设十道作为监察区是始于什么时期？",
                          options=["开元时期", "贞观时期"], elapsed=1.9, transcribed="(略)")
        app.last_answer = first
        app.record_wrong_answer()
        root.update()
        app.last_answer = wh.Answer(index=2, count=2, option="两轮",
                                    question="另一道题？",
                                    options=["一轮", "两轮"], elapsed=1.0, transcribed="(略)")
        app.record_choice.set(2)
        app._save_record()
        root.update()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["corrections"][0]["question"] == "唐代设十道作为监察区是始于什么时期？", data
        root.destroy()
        path.unlink(missing_ok=True)
```

并登记：`("记错题按钮写入", t_record_button),`、`("记错题用开窗快照", t_record_uses_snapshot),`。

- [ ] **Step 2: 跑测试确认失败**

预期 `AttributeError: 'App' object has no attribute 'record_wrong_answer'`。

- [ ] **Step 3: 加按钮**

`_build()` 里第二行（`row2`）改成三个按钮：

```python
        self._button(row2, "测试 API", self.test_api).pack(side="left")
        self._button(row2, "查看识别文本", self.show_transcript).pack(side="left", padx=(8, 0))
        self._button(row2, "记错题", self.record_wrong_answer).pack(side="left", padx=(8, 0))
```

- [ ] **Step 4: 实现 `record_wrong_answer()`**

```python
    def record_wrong_answer(self) -> None:
        """把当前这道题记进纠正表：弹窗里点正确的那一项即可。"""
```

要点：`self.last_answer is None` → `set_status("还没有识别结果，先按 F8 截一张题", WARN)` 并 return；否则 `self.record_answer = self.last_answer`（快照，见 Review Focus 第 3 条）。弹窗 `tk.Toplevel(self.root)`：标题「记错题」、`attributes("-topmost", True)`、`grab_set()`；内容依次为题干 Label（`wraplength=520`、`justify="left"`）、每个选项一个 `tk.Radiobutton(..., variable=self.record_choice, value=序号, text=f"第 {n} 个：{选项}")`（`self.record_choice = tk.IntVar(value=0)`）、一行关键字 Entry（`self.record_key_entry`，预填 `answer.question.rstrip("？? ")`，`width=44`）、一行 JSON 预览 Label（初始 `{"question": 关键字, "answer": 待选}`，点选后随选择刷新，可省略刷新但必须初始可见）、底部 `[取消] [保存]` 两个按钮（保存 → `self._save_record`，取消 → `self.record_win.destroy()`）。窗口尺寸 `560x420`，居中于主窗。

- [ ] **Step 5: 实现 `_save_record()`**

```python
    def _save_record(self) -> None:
        """读取弹窗里的选择并写入纠正表；失败时把原因写在状态栏。"""
```

要点：`picked = int(self.record_choice.get() or 0)`；不在 `1..len(answer.options)` → `set_status("先选一个正确的选项", WARN)` 并 return；`key = self.record_key_entry.get().strip() or self.record_answer.question`；`try: record_correction(key, self.record_answer.options[picked - 1])` 捕获 `(ValueError, OSError)` → `set_status(f"没记上：{exc}", ERR)` 并 return；成功后 `self.record_win.destroy()` 并 `set_status(f"已记入纠正表：第 {picked} 个（{选项}）· 下次 F8 直接命中", OK)`。

- [ ] **Step 6: 跑测试确认通过**

预期两项 UI 测试与全量用例一起 PASS。

- [ ] **Step 7: 提交（可选）**

```bash
git add weread_pc/weread_helper.py weread_pc/tests/mock_e2e.py
git commit -m "feat: add record-wrong-answer button"
```

---

### Task 3: 版本、文档与全量回归

**Files:**
- Modify: `weread_pc/weread_helper.py`（`APP_VERSION`）
- Modify: `weread_pc/使用说明.md`（「界面说明」表格 + 「答错了怎么办」下的按钮用法）
- Modify: `weread_pc/README.md`（纠正表小节加一句按钮用法）

**Interfaces:**
- Consumes: Task 1/2 的行为。
- Produces: 无（纯文档与版本）。

- [ ] **Step 1: 版本号**

`APP_VERSION = "1.4.0"` → `APP_VERSION = "1.4.1"`。

- [ ] **Step 2: 更新 `使用说明.md`**

「界面说明」表格加一行：

```markdown
| 记错题 | 答错时点它：弹窗里点正确的那一项，写进纠正表，下次同一题直接命中 |
```

「答错了怎么办：纠正表」小节末尾加一段：按钮用法（点按钮 → 选正确选项 → 保存 → 状态栏提示），说明关键字默认取整句题干、可改短；文件位置与格式不变。

- [ ] **Step 3: 更新 `README.md`**

「答错过的题：纠正表」小节末尾加一句：运行中可直接点「记错题」按钮写入，不必手改 JSON。

- [ ] **Step 4: 全量回归**

按 Global Constraints 的命令跑，预期末行「全部通过」，且列表里能看到 `记错题写入新条目`…`记错题用开窗快照` 七项全部 PASS。

- [ ] **Step 5: 提交（可选）**

```bash
git add weread_pc
git commit -m "docs: document record-wrong-answer button; bump 1.4.1"
```
