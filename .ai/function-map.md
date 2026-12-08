# weread_helper.py 函数地图（带行号）

> **基准**：commit `6e0bb9f`（2026-12-08），共 2042 行，APP_VERSION 1.4.2。
> **行号会漂移**：代码改动后以函数名为准，用 `grep -n "^def 名字\|^    def 名字" weread_helper.py` 重新定位；改动较大时应更新本文件（这是给 AI 接手的活地图，不是一次性快照）。

## 主链路（读代码先看这条）

```
main() 2016
└─ App._poll_hotkey 2005   ← F8 触发（GetAsyncKeyState 0x77）
   └─ App.capture 1502     ← 截屏（PIL.ImageGrab），encode_jpeg 压缩
      └─ App._start 1591 → App._worker 1600（后台线程）
         └─ solve 1070     ← ★ 答题总编排
            ├─ transcribe 489          识图：截图 → QUESTION/OPTION 文本
            ├─ parse_transcription 541 → Question
            ├─ match_correction 794    纠正表命中 → 直接返回（model="纠正表"，不调判断模型）
            └─ decide 718              判断（内部含搜索兜底）
               ├─ _ask_answer 655      组提示词（此处注入知识卡片）→ 按顺序问判断模型
               │  └─ cards_block(match_cards(question)) 前置注入（cfg.cards_inject 开关）
               └─ ANSWER=0 没把握时 → evidence() 闭包 → web_search 554 → 带摘要重问
```

界面线程模型：答题在后台线程跑（`_worker`），结果经 `answer_queue` 回主线程（`_poll_queue` 用 `root.after` 轮询）。改界面代码时不要在后台线程碰 tkinter 控件。

## 分区明细

### 1. 模块头与常量（约 1–86）
模块 docstring（三阶段流程说明）、imports（全部标准库；tkinter 在 `main`/`App.__init__` 内延迟导入）、`APP_NAME`/`APP_VERSION`、`APP_DIR`/`CONFIG_PATH`/`LOG_PATH`（运行时数据在 `%APPDATA%\WereadHelper`，可用环境变量 `WEREAD_HELPER_HOME` 重定向）、`DEFAULT_ENDPOINT`/`DEFAULT_MODEL`/`DEFAULT_DECIDE_MODEL`、界面颜色与字体常量、`IMAGE_MAX_EDGE`、提示词模板 `DECIDE_TEMPLATE`/`DECIDE_WEB_TEMPLATE`/`CATEGORY_GUARD`/`EVIDENCE_HOW`/`ANSWER_HOW`、正则 `QUESTION_RE`/`_PUNCT_RE`/`_ZW_CHARS`、内置内置纠正表与内置知识卡片常量、TLS 连接池 `_POOL`。

### 2. 日志与 DPAPI 加密（87–146）
| 行 | 名字 | 说明 |
| --- | --- | --- |
| 87 | `log(message)` | 追加写 `%APPDATA%\WereadHelper\helper.log`（含时间戳；不记 Key） |
| 97 | `class _Blob` | DPAPI 的 CDataBlob 结构体 |
| 101 | `_dpapi(data, protect)` | 调 Windows DPAPI 加/解密，仅 win32 |
| 120 | `protect_key(key)` | Key → `"dpapi:" + base64`（存 config 前调用） |
| 130 | `unprotect_key(stored)` | 逆向；读不出返回空串 |

### 3. 配置（147–212）
| 行 | 名字 | 说明 |
| --- | --- | --- |
| 147 | `class Config` | dataclass：endpoint、识图/判断/备用判断模型、search_count、region、ask_evidence、cards_inject、api_key 等 |
| 162 | `Config.load()` | 读 config.json + 老版本迁移（缺字段用默认，`config_version` 6） |
| 201 | `Config.save()` | 写回；api_key 先 `protect_key` 加密 |

### 4. HTTP 与端点层（213–488）
| 行 | 名字 | 说明 |
| --- | --- | --- |
| 213 | `class ApiError` | 带 `status` 的业务异常；界面按 status 给友好提示 |
| 219 | `_validate_endpoint(endpoint)` | 校验/规整根地址，拒绝非 https 白名单外主机 |
| 238 | `_pool_key(url)` | 连接池键（https 才入池） |
| 245 | `_drop_conn(key)` | 丢弃池中连接（401 等场景防复用坏连接） |
| 255 | `_pooled_post(url, headers, body, timeout)` | 复用 TLS 连接 POST，返回 (status, body)；不适用返回 None |
| 287 | `prewarm(endpoint)` | 启动时预建 TLS，首题省 0.2~0.5s 握手 |
| 307 | `_post(url, headers, payload, timeout)` | 统一 POST：连接池 → urllib 回退；抛 ApiError（friendly 文案） |
| 360 | `_friendly_http(status, detail)` | HTTP 状态码 → 中文提示（401=Key 无效等） |
| 378 | `clean(text)` | 空白规整 |
| 385 | `sanitize_key(raw)` | 去 Key 里的空格/换行/零宽字符 |
| 390 | `_as_bool(value, default)` | 手改 config 写 `"false"` 字符串也能关掉开关 |
| 404 | `_anthropic_text(data)` | 从 Anthropic 格式响应取正文 |
| 419 | `_post_text(url, headers, payload, timeout)` | 请求并取正文；输出被 max_tokens 截断时加大预算重试一次（deepseek-flash 思考链会吃预算，所以统一关思考） |
| 456 | `encode_jpeg(image, max_edge, quality)` | 等比缩放压 JPEG；窄框截图（长边<900px）用更高画质保汉字 |
| 477 | `_model_payload(cfg, content, max_tokens, model)` | 组请求体，统一关思考链 |

### 5. 识图与转写（489–553）
| 行 | 名字 | 说明 |
| --- | --- | --- |
| 489 | `transcribe(jpeg, cfg)` | 识图模型把截图转写成固定格式 `QUESTION:`/`OPTION1:`…（人名年代要求逐字） |
| 525 | `class Question` | dataclass：text + options |
| 529 | `Question.search_query(limit)` | 题干+选项压成 1~128 字搜索 query（必须带选项，指代题只搜题干会跑偏） |
| 541 | `parse_transcription(text)` | 正则解析转写文本 → Question；解析不出抛 ApiError |

### 6. 搜索兜底（554–629）
| 行 | 名字 | 说明 |
| --- | --- | --- |
| 554 | `web_search(query, cfg)` | DeepSeek 官方 Search API，3~8 条摘要；只被 decide 的 evidence 回调按需调用 |

### 7. 判断层（630–766）
| 行 | 名字 | 说明 |
| --- | --- | --- |
| 630 | `_decide_models(cfg)` | 尝试顺序：判断模型 → 备用判断 → 识图模型（账号缺哪个自动顺延） |
| 640 | `_answer_index(text)` | 解析 `ANSWER=k`，取**最后一个**（先写依据时正文会提到别的选项）；0=没把握 |
| 655 | `_ask_answer(question, cfg, evidence)` | 组提示词（分类守卫 CATEGORY_GUARD + 知识卡片前置注入）→ 按序问模型；0 换下一个；400/404 也换下一个；越界报错；返回 (序号, 实际模型) |
| 718 | `decide(question, cfg, evidence_provider)` | 先凭知识答；模型答 0 才调 evidence_provider 搜网、带摘要（DECIDE_WEB_TEMPLATE）重问；返回 (index, count, used_web, model) |

### 8. 纠正表（767–902）
| 行 | 名字 | 说明 |
| --- | --- | --- |
| 767 | `normalize_key(text)` | 去空白标点小写——OCR 细微出入也能匹配 |
| 772 | `corrections_path()` | `%APPDATA%\WereadHelper\corrections.json` |
| 777 | `load_corrections()` | 自定义在前（覆盖内置同题）、内置在后；文件坏只记日志 |
| 794 | `match_correction(question)` | 包含匹配关键字；正确选项必须真出现在本次识别的选项里，对不上就弃用返回 (0,"") |
| 818 | `record_correction(question_key, answer, note)` | 写一条（同 key 覆盖）；关键字规范化后至少 6 字 |

### 9. 知识卡片（903–1054，v1.4.2）
| 行 | 名字 | 说明 |
| --- | --- | --- |
| 903 | `cards_path()` | `knowledge_cards.json`，格式 `{"cards":[{id,keys,text}]}` |
| 911 | `_valid_keys(keys)` | 关键词≥2 汉字（专名如 CIA 放宽 3 字符）；太短拒收 |
| 923 | `card_id_for(question_key)` | id=整句规范化题干（不截断，防模板题干互覆） |
| 928 | `load_cards()` | 用户在前（同 id 覆盖内置 6 张）、内置在后 |
| 949 | `match_cards(question, limit=2)` | 题干命中关键词即中；长关键词优先；最多 2 条 |
| 963 | `draft_card(question, answer_text, cfg)` | 让模型压成一句知识点+关键词；失败降级「题干→答案」模板 |
| 999 | `cards_block(cards)` | 拼提示词段落；**空列表返回空串→提示词与无卡片时逐字一致**（实验的核心约束） |
| 1010 | `save_card(card_id, keys, text)` | 写一张（同 id 覆盖），原子写 |

### 10. 答题主链路（1055–1151）
| 行 | 名字 | 说明 |
| --- | --- | --- |
| 1055 | `class Answer` | dataclass：index/count/option/question/options/elapsed/transcribed/stages/model/corrected/note |
| 1070 | `solve(jpeg, cfg, stage)` | ★ 总编排：识图 → 纠正表（命中直接返回）→ decide（内部按需搜网）；stage 回调向界面报阶段文字 |

### 11. 界面 `class App`（1164–2014）
| 行 | 名字 | 说明 |
| --- | --- | --- |
| 1152 | `_enable_dpi_awareness()` | Per-Monitor DPI 感知（win32） |
| 1165 | `App.__init__(root)` | 延迟 `import tkinter`；建 Config、队列、状态 |
| 1187 | `App._build()` | 全部控件布局（小窗：答案大字、题干选项、状态栏、按钮行、设置面板） |
| 1321 | `_on_resize(event)` | 设置面板展开时自适应宽度 |
| 1328/1339/1344 | `_button/_label/_entry` | 控件工厂 |
| 1353 | `toggle_settings()` | 展开/收起设置 |
| 1363 | `_fit_on_screen()` | 窗口超高时上移，按钮不被屏幕裁掉 |
| 1370 | `save_settings()` | 读输入→校验→Config.save()（Key 加密） |
| 1414 | `_refresh_region_label()` | 「区域 520×640」标签 |
| 1422/1425 | `set_status / _set_busy` | 状态栏文字 / 忙时禁按钮 |
| 1430 | `pick_region()` | 全屏半透明遮罩拖框选区域（内嵌 on_press/on_drag/on_release/finish/cancel；Esc 取消） |
| 1502 | `capture()` | F8/按钮入口：藏窗→ImageGrab 截区域→encode_jpeg→`_start` |
| 1545 | `test_api()` | 自绘假题目（`_test_image` 1559）跑全链路验证 Key/余额 |
| 1575 | `_snapshot()` | 从界面控件读出一份 Config（答题用这份快照） |
| 1591 | `_start(jpeg, label)` | 置忙态 → 起 `_worker` 线程 |
| 1600 | `_worker(cfg, jpeg)` | 后台线程调 `solve`，结果/异常进队列 |
| 1613 | `_poll_queue()` | 主线程 `after` 轮询队列：答案/错误/诊断/卡片草稿分发 |
| 1631/1652 | `_show_answer / _show_error` | 结果展示（含纠正表命中、耗时）/ 失败记录与展示 |
| 1661 | `_report_window(title)` | 弹文本窗（带「复制全部」） |
| 1687/1774 | `show_last_error / show_transcript` | 上次错误 / 识别文本（调试） |
| 1703/1717 | `diagnose / _run_diag` | 网络与接口逐项诊断（连通→鉴权→搜索） |
| 1794 | `record_wrong_answer()` | 记错题弹窗：列识别结果，点正确项 |
| 1904/1917 | `_refresh_record_preview / _on_record_choice` | 「将写入」预览 / 选中后触发卡片草稿 |
| 1922 | `_maybe_fill_card_draft()` | 后台线程调 `draft_card`（界面不等网络） |
| 1946 | `_apply_card_draft(token, …)` | token 防串台：同次点选且用户没手改才填草稿 |
| 1964 | `_save_record()` | 写纠正表；关键词非空再写知识卡片 |
| 2005 | `_poll_hotkey()` | `GetAsyncKeyState(0x77)` 轮询 F8（改热键就是改这里：F9=0x78、F10=0x79） |

### 12. 入口（2016–2042）
| 行 | 名字 | 说明 |
| --- | --- | --- |
| 2016 | `main()` | DPI → Tk → App → 右上角定位 → 后台 `prewarm` 线程 → mainloop |
| 2037 | `__main__` | 异常写 helper.log 再 raise（调试启动.bat 的控制台能看到） |

## 调试提示

- 改提示词/判断逻辑：先跑 `python tests\mock_e2e.py`（离线、免费、60 项），它会断言提示词结构（如卡片未命中时逐字不变）。
- 改界面布局：`python tests\ui_shot.py` 会把四张截图重新生成到 `assets\`。
- 改后想发 exe：`powershell -ExecutionPolicy Bypass -File .\scripts\打包exe.ps1`（会自动装缺的 Pillow，产物守卫防缺依赖）。
- 真实调用的实验脚本在 `tests/`（会花钱），不要在调试中随手跑。
