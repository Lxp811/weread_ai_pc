# 知识卡片注入 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把错题压成知识点卡片，判断时按关键词命中注入最多 2 条，让错题帮到以后的新题；没命中时提示词逐字不变。

**Architecture:** 数据层 `load_cards/ match_cards/ save_card`（用户文件 + 内置卡片）→ 提示词层在 `_ask_answer` 里按命中追加一段提醒 → 界面层在「记错题」弹窗里生成可编辑草稿并随纠正表一起保存。

**Tech Stack:** Python 3.10+、tkinter（标准库）、Pillow（不碰）。项目在 `002_weread_pc/`。

**Spec:** `docs/superpowers/specs/2026-12-08-knowledge-cards-design.md`

## Global Constraints

- 只用标准库，不新增依赖；卡片路径 `cards_path() = APP_DIR / "knowledge_cards.json"`。
- 卡片格式 `{"cards": [{"id": str, "keys": [str], "text": str}]}`；原子写（`.tmp` → `replace`）。
- 内置只放 6 张**已核实**卡片：雪莲、相扑、煤冶铁、续弦、长尾猴、晴翠。
- 关键词每个至少 2 个汉字；命中上限 2 条；**没有命中时提示词与现状逐字一致**。
- 新增配置 `cards_inject: bool = True`，`config_version` 5→6（沿用旧迁移逻辑，只读新字段）。
- 版本号 1.4.1 → 1.4.2。
- **测试命令**（沙箱不能写项目目录，复制到临时目录跑）：

```powershell
$src='E:\001_program_code\258_Ai_work\002_weread_pc'; $dst=Join-Path $env:TEMP 'weread_verify'
Remove-Item -Recurse -Force $dst -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path "$dst\tests" -Force | Out-Null
Copy-Item "$src\weread_helper.py","$src\requirements.txt" -Destination $dst
Copy-Item "$src\tests\*.py","$src\tests\*.json" -Destination "$dst\tests"
$py='C:\Users\24207\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
$env:PYTHONIOENCODING='utf-8'; cd $dst; & $py -B tests\mock_e2e.py
```

- **提交步骤默认跳过**：沙箱不能写 `.git`，用户未要求提交。

## Review Focus

- 卡片文件被写成非法 JSON → 只记日志、判断照常，不能崩，也不能把文件清空。
- 关键词为空或少于 2 个汉字 → 拒绝写入卡片；否则会命中所有题，把答案带偏是全局性的。
- 没有命中时提示词必须与现状**逐字一致**——否则所有题的准确率都被无意改变，而没人会发现。
- 生成卡片草稿的模型调用失败/超时 → 弹窗仍能打开、能保存（降级成「题干 → 答案」模板），不能卡住。
- 用户卡片与内置同 id → 用户优先；否则用户改了措辞却永远不生效。

---

### Task 1: 卡片数据层

**Files:**
- Modify: `002_weread_pc/weread_helper.py`（放在 `record_correction()` 之后）
- Test: `002_weread_pc/tests/mock_e2e.py`

**Interfaces:**
- Consumes: `APP_DIR`、`clean()`、`log()`、`json`、`datetime`。
- Produces:
  - `cards_path() -> Path`
  - `BUILTIN_CARDS: list[dict]`（6 条，字段 `id/keys/text`）
  - `load_cards() -> list[dict]`
  - `match_cards(question: Question, limit: int = 2) -> list[dict]`
  - `save_card(card_id: str, keys: list, text: str) -> Path`

- [ ] **Step 1: 写失败测试**

在 `tests/mock_e2e.py` 的 `main()` 里、`t_record_single_window()` 之后加：

```python
    def t_cards_match_basic():
        """按关键词命中卡片。"""
        path = wh.cards_path()
        path.unlink(missing_ok=True)
        try:
            wh.save_card("xuelian", ["雪莲"], "雪莲花：按《汉语大词典》花为深红色。")
            q = wh.Question(text="雪莲花的花是什么颜色？", options=["深红色", "白色"])
            hits = wh.match_cards(q)
            assert len(hits) == 1 and hits[0]["id"] == "xuelian", hits
            assert wh.match_cards(wh.Question(text="世界第一大内海？", options=["里海", "地中海"])) == []
        finally:
            path.unlink(missing_ok=True)

    def t_cards_match_limit():
        """命中多条时最多返回 2 条，且长关键词优先。"""
        path = wh.cards_path()
        path.unlink(missing_ok=True)
        try:
            wh.save_card("a", ["雪莲"], "短关键词")
            wh.save_card("b", ["雪莲花的花"], "长关键词")
            wh.save_card("c", ["雪莲花"], "另一个")
            q = wh.Question(text="雪莲花的花是什么颜色？", options=["深红色", "白色"])
            hits = wh.match_cards(q)
            assert len(hits) == 2, hits
            assert hits[0]["id"] == "b", hits   # 关键词最长，排第一
        finally:
            path.unlink(missing_ok=True)

    def t_cards_bad_file():
        """卡片文件写坏：只记日志，判断照常（用内置卡片）。"""
        path = wh.cards_path()
        path.write_text("{ 这不是 JSON", encoding="utf-8")
        try:
            cards = wh.load_cards()
            assert any(card["id"] == "xuelian" for card in cards), cards
        finally:
            path.unlink(missing_ok=True)

    def t_cards_user_override():
        """用户卡片与内置同 id：用户优先。"""
        path = wh.cards_path()
        path.unlink(missing_ok=True)
        try:
            wh.save_card("xuelian", ["雪莲"], "用户改过的文案")
            cards = {card["id"]: card for card in wh.load_cards()}
            assert cards["xuelian"]["text"] == "用户改过的文案", cards["xuelian"]
        finally:
            path.unlink(missing_ok=True)

    def t_cards_reject_short_key():
        """关键词太短会命中所有题，直接拒绝。"""
        try:
            wh.save_card("bad", ["雪"], "太短")
        except ValueError as exc:
            assert "关键词" in str(exc), exc
        else:
            raise AssertionError("过短关键词应该被拒绝")
```

并登记：`("卡片命中", t_cards_match_basic),`、`("卡片命中上限", t_cards_match_limit),`、`("卡片文件写坏", t_cards_bad_file),`、`("卡片用户覆盖内置", t_cards_user_override),`、`("卡片拒绝短关键词", t_cards_reject_short_key),`。

- [ ] **Step 2: 跑测试确认失败**

按 Global Constraints 跑，预期 5 项 FAIL（`AttributeError: module ... has no attribute 'cards_path'` 之类）。

- [ ] **Step 3: 实现数据层**

```python
BUILTIN_CARDS = [...]      # 6 条，见 Global Constraints

def cards_path() -> Path: ...
def load_cards() -> list: ...          # 用户条目在前，同 id 覆盖内置；坏文件只记日志
def match_cards(question: Question, limit: int = 2) -> list: ...
def save_card(card_id: str, keys: list, text: str) -> Path: ...
```

要点：`save_card` 对每个 key 做 `clean()`，任一经规范化后少于 2 字 → `raise ValueError("关键词太短（至少 2 个字）")`；
`text` 为空同样报错；读旧文件坏掉时先备份成 `knowledge_cards.json.bad-<时间戳>`（不用保留可用，但不能静默丢）。

- [ ] **Step 4: 跑测试确认通过**（这 5 项 PASS，其余不变）
- [ ] **Step 5: 提交（可选，见 Global Constraints）**

---

### Task 2: 注入提示词与开关

**Files:**
- Modify: `002_weread_pc/weread_helper.py`（`_ask_answer()`、`Config`、`_snapshot()`）
- Test: `002_weread_pc/tests/mock_e2e.py`

**Interfaces:**
- Consumes: Task 1 的 `match_cards()`、`load_cards()`。
- Produces: `cards_block(cards: list) -> str`（空列表返回 `""`）；`Config.cards_inject: bool`。

- [ ] **Step 1: 写失败测试**

```python
    def t_cards_prompt_injected():
        """命中卡片时，判断提示词里带上卡片原文和「别被带偏」的说明。"""
        path = wh.cards_path()
        path.unlink(missing_ok=True)
        CALLS.clear()
        MODE["vision"] = ("QUESTION: 雪莲花的花是什么颜色？\n"
                          "OPTION1: 深红色\nOPTION2: 白色")
        try:
            wh.save_card("xuelian", ["雪莲"], "雪莲花：按《汉语大词典》花为深红色。")
            wh.solve(wh.encode_jpeg(make_image()), cfg())
            prompts = [c[3]["messages"][0]["content"] for c in CALLS
                       if c[0] == "/anthropic/v1/messages"]
            texts = [p for p in prompts if isinstance(p, str)]
            assert any("别被它带偏" in p and "深红色" in p for p in texts), texts
        finally:
            MODE["vision"] = None
            path.unlink(missing_ok=True)

    def t_cards_prompt_unchanged():
        """没命中时提示词必须与「不带卡片」时逐字一致。"""
        path = wh.cards_path()
        path.unlink(missing_ok=True)
        try:
            CALLS.clear()
            wh.solve(wh.encode_jpeg(make_image()), cfg())
            with_cards = [c[3]["messages"][0]["content"] for c in CALLS
                          if c[0] == "/anthropic/v1/messages"
                          and isinstance(c[3]["messages"][0]["content"], str)][0]
            CALLS.clear()
            wh.solve(wh.encode_jpeg(make_image()), cfg(cards_inject=False))
            without = [c[3]["messages"][0]["content"] for c in CALLS
                       if c[0] == "/anthropic/v1/messages"
                       and isinstance(c[3]["messages"][0]["content"], str)][0]
            assert with_cards == without, (with_cards[-200:], without[-200:])
        finally:
            path.unlink(missing_ok=True)

    def t_cards_switch_off():
        """关掉开关后，即使命中也不注入。"""
        path = wh.cards_path()
        path.unlink(missing_ok=True)
        CALLS.clear()
        MODE["vision"] = ("QUESTION: 雪莲花的花是什么颜色？\n"
                          "OPTION1: 深红色\nOPTION2: 白色")
        try:
            wh.save_card("xuelian", ["雪莲"], "雪莲花：按《汉语大词典》花为深红色。")
            wh.solve(wh.encode_jpeg(make_image()), cfg(cards_inject=False))
            prompts = [c[3]["messages"][0]["content"] for c in CALLS
                       if c[0] == "/anthropic/v1/messages"]
            assert not any("别被它带偏" in p for p in prompts if isinstance(p, str)), prompts
        finally:
            MODE["vision"] = None
            path.unlink(missing_ok=True)
```

登记三项；预期 Step 2 全 FAIL（`TypeError: ... unexpected keyword argument 'cards_inject'`）。

- [ ] **Step 2: 跑测试确认失败**
- [ ] **Step 3: 实现 `cards_block()` 与 `_ask_answer()` 注入**

`cards_block(cards)`：空 → `""`；否则返回

```
下面是你以前答错过的题的知识点，只当提醒；和本题无关就忽略，别被它带偏：
- <text>
- <text>

```

`_ask_answer()` 里在算好 `how` 之后：`block = cards_block(match_cards(question)) if cfg.cards_inject else ""`，
`block` 非空时 `how = block + how`。**不要改模板**（保证无命中时逐字一致）。
`Config` 加 `cards_inject: bool = True`，`load()` 读 `data.get("cards_inject", True)`，`config_version = 6`，`_snapshot()` 带上。

- [ ] **Step 4: 跑测试确认通过**（含无命中逐字一致那项）
- [ ] **Step 5: 提交（可选）**

---

### Task 3: 记错题弹窗生成草稿并保存卡片

**Files:**
- Modify: `002_weread_pc/weread_helper.py`（`record_wrong_answer()`、`_save_record()`；新增 `draft_card()`）
- Test: `002_weread_pc/tests/mock_e2e.py`（mock server 增加 `MODE["draft"]` 分支）

**Interfaces:**
- Consumes: Task 1 的 `save_card()`、`record_correction()`。
- Produces: `draft_card(question: Question, answer_text: str, cfg: Config) -> tuple[str, list]`（知识点文案、关键词）。

- [ ] **Step 1: 写失败测试**

先在 mock server 的 `/anthropic/v1/messages` 文本分支里加：

```python
            if MODE["draft"] and "整理错题本" in content:
                return self._send(200, {"content": [{"type": "text", "text":
                    "知识点：雪莲花按词典花为深红色，别按观感选白色。\n关键词：雪莲、雪莲花"}]})
```

再加测试：

```python
    def t_record_writes_card():
        """记错题时填了关键词，就同时写一张卡片。"""
        import tkinter as _tk
        cards = wh.cards_path()
        corr = wh.corrections_path()
        cards.unlink(missing_ok=True)
        corr.unlink(missing_ok=True)
        root = _tk.Tk(); root.withdraw()
        app = wh.App(root); root.update()
        app.last_answer = wh.Answer(
            index=2, count=2, option="白色", question="雪莲花的花是什么颜色？",
            options=["深红色", "白色"], elapsed=1.0, transcribed="(略)")
        app.record_wrong_answer(); root.update()
        app.record_choice.set(1)
        app.record_keys_var.set("雪莲、雪莲花")
        app.record_text_widget.delete("1.0", "end")
        app.record_text_widget.insert("1.0", "雪莲花：按《汉语大词典》花为深红色。")
        app._save_record(); root.update()
        data = json.loads(cards.read_text(encoding="utf-8"))
        assert data["cards"][0]["keys"] == ["雪莲", "雪莲花"], data
        assert "深红色" in data["cards"][0]["text"], data
        root.destroy()
        cards.unlink(missing_ok=True); corr.unlink(missing_ok=True)

    def t_record_no_keys_no_card():
        """关键词留空：只写纠正表，不产卡片。"""
        import tkinter as _tk
        cards = wh.cards_path(); corr = wh.corrections_path()
        cards.unlink(missing_ok=True); corr.unlink(missing_ok=True)
        root = _tk.Tk(); root.withdraw()
        app = wh.App(root); root.update()
        app.last_answer = wh.Answer(index=1, count=2, option="甲",
                                    question="某道题的题干在这里", options=["甲", "乙"],
                                    elapsed=1.0, transcribed="(略)")
        app.record_wrong_answer(); root.update()
        app.record_choice.set(2)
        app.record_keys_var.set("")
        app._save_record(); root.update()
        assert not cards.exists(), "关键词为空却写了卡片"
        assert corr.exists(), "纠正表没写"
        root.destroy()
        corr.unlink(missing_ok=True)

    def t_draft_fallback():
        """生成草稿失败时降级成模板文案，弹窗照样能保存。"""
        import tkinter as _tk
        cards = wh.cards_path(); corr = wh.corrections_path()
        cards.unlink(missing_ok=True); corr.unlink(missing_ok=True)
        root = _tk.Tk(); root.withdraw()
        app = wh.App(root); root.update()
        app.last_answer = wh.Answer(index=1, count=2, option="甲",
                                    question="某道题的题干在这里", options=["甲", "乙"],
                                    elapsed=1.0, transcribed="(略)")
        app.record_wrong_answer(); root.update()      # mock 回 "ok"，解析失败 → 模板
        text = app.record_text_widget.get("1.0", "end").strip()
        assert "→" in text, text
        app.record_choice.set(2)
        app._save_record(); root.update()
        assert corr.exists(), "纠正表没写"
        root.destroy()
        corr.unlink(missing_ok=True)
```

登记三项。

- [ ] **Step 2: 跑测试确认失败**（预期 `AttributeError: 'App' object has no attribute 'record_keys_var'`）
- [ ] **Step 3: 实现**

`draft_card()`：一次模型调用（`_post_text`，`max_tokens=200`），提示词以「你在整理错题本」开头，要求两行输出
「知识点：…」「关键词：A、B」；解析失败或调用异常 → 返回 `(f"{题干} → {正确答案}", [])`。
`record_wrong_answer()` 里在原有控件之下加：「知识点」`tk.Text(height=3)` → `self.record_text_widget`；
「关键词」`tk.Entry(textvariable=...)` → `self.record_keys_var`；打开弹窗时先 `draft_card()` 填这两个控件。
`_save_record()` 在写完纠正表后：解析 `record_keys_var`（中文顿号/逗号/空格分隔），过滤掉少于 2 字的，
都为空就只写纠正表；否则 `save_card(规范化题干前 12 字, keys, text)`，失败 `set_status(f"纠正表已记，卡片没记上：{exc}", WARN)`。

- [ ] **Step 4: 跑测试确认通过**
- [ ] **Step 5: 提交（可选）**

---

### Task 4: 版本、文档、全量回归

**Files:**
- Modify: `002_weread_pc/weread_helper.py`（`APP_VERSION`）
- Modify: `002_weread_pc/使用说明.md`、`002_weread_pc/README.md`
- Modify: `002_weread_pc/tests/qa_regression.json`（无；只是确认没坏）

- [ ] **Step 1: 版本号** `APP_VERSION = "1.4.1"` → `"1.4.2"`。
- [ ] **Step 2: 文档**：`使用说明` 加一节「错题怎么帮到新题」（机制、`knowledge_cards.json` 格式、`cards_inject` 开关、
  一句话卡片措辞会反噬所以可编辑）；`界面说明` 表格「记错题」一行补「知识点/关键词」；README 加三行。
- [ ] **Step 3: 全量回归**：按 Global Constraints 跑，预期「全部通过」，用例数 = 41 + 新增 11。
- [ ] **Step 4: 提交（可选）**
