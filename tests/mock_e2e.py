#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线自测：用本地 mock 的 DeepSeek 服务验证整条答题链路。

不访问外网。运行：python tests/mock_e2e.py
"""

import json
import os
import socket
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
os.environ.setdefault("no_proxy", "127.0.0.1,localhost")

import weread_helper as wh  # noqa: E402

CALLS = []
MODE = {"search_empty": False, "auth": 200, "bad_index": False,
        "truncate": False, "no_pro": False, "abstain": False, "abstain_calls": 0,
        "vision": None, "verbose": False, "draft": False, "draft_delay": 0.0}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # 静音
        pass

    def _send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        CALLS.append((self.path, self.headers.get("x-api-key"),
                      self.headers.get("Authorization"), payload))

        if MODE["auth"] != 200:
            return self._send(MODE["auth"], {"error": {"message": "bad key"}})

        if self.path == "/v1/tools/search":
            query = payload["query"]
            assert 1 <= len(query) <= 128, f"query 长度越界: {len(query)}"
            assert payload["count"] in range(3, 9)
            if MODE["search_empty"]:
                return self._send(200, {"results": []})
            return self._send(200, {"results": [
                {"title": "中国首都 - 百科", "url": "https://example.com/a",
                 "summary": "北京是中华人民共和国的首都。"},
                {"title": "首都资料", "url": "https://example.com/b",
                 "summary": "北京为政治文化中心。"},
            ]})

        if self.path == "/anthropic/v1/messages":
            if MODE["no_pro"] and payload.get("model") == "deepseek-v4-pro":
                return self._send(404, {"error": {"message": "model not found"}})
            content = payload["messages"][0]["content"]
            if isinstance(content, list):
                kinds = [c.get("type") for c in content]
                assert kinds == ["text", "image"], kinds
                assert content[1]["source"]["type"] == "base64"
                assert content[1]["source"]["media_type"] == "image/jpeg"
                raw = BytesIO(__import__("base64").b64decode(
                    content[1]["source"]["data"]))
                from PIL import Image
                img = Image.open(raw)
                assert img.format == "JPEG" and max(img.size) <= 1600, img.size
                text = MODE["vision"] or ("QUESTION: 微信读书的「每日一答」每天可以答几轮？\n"
                                          "OPTION1: 一轮\nOPTION2: 两轮\nOPTION3: 三轮")
                return self._send(200, {"content": [{"type": "text", "text": text}]})
            if MODE["draft"] and "整理错题本" in content:
                if MODE["draft_delay"]:
                    time.sleep(MODE["draft_delay"])
                return self._send(200, {"content": [{"type": "text", "text":
                    "知识点：雪莲花按词典花为深红色，别按观感选白色。\n关键词：雪莲、雪莲花"}]})
            idx = 4 if MODE["bad_index"] else 2
            if "ANSWER" not in content:      # 诊断里那句「只回复 ok」
                return self._send(200, {"content": [{"type": "text", "text": "ok"}]})
            if MODE["truncate"] and payload.get("max_tokens", 0) < 500:
                return self._send(200, {
                    "stop_reason": "max_tokens",
                    "content": [{"type": "thinking", "thinking": "思考中，被截断"}]})
            if MODE["verbose"]:
                # 模拟「先写依据」的输出：正文先提到第 1 个，最后才是 ANSWER=2
                return self._send(200, {"content": [
                    {"type": "text", "text": "先看题干问的是几轮，排除第 1 个。\nANSWER=2"}]})
            if MODE["abstain"]:
                MODE["abstain_calls"] += 1
                if MODE["abstain_calls"] == 1:
                    return self._send(200, {"content": [
                        {"type": "text", "text": "ANSWER=0"}]})
            return self._send(200, {"content": [
                {"type": "text", "text": f"ANSWER={idx}"}]})

        return self._send(404, {"error": {"message": "not found"}})


def start_server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def make_image(size=(900, 700)):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", size, (8, 30, 60))
    d = ImageDraw.Draw(img)
    d.text((40, 60), "微信读书 每日一答", fill=(255, 255, 255))
    d.text((40, 200), "A. 一轮", fill=(220, 235, 255))
    d.text((40, 300), "B. 两轮", fill=(220, 235, 255))
    return img


def check(name, fn):
    try:
        fn()
        print(f"  PASS  {name}")
        return True
    except Exception as exc:
        print(f"  FAIL  {name}: {exc}")
        traceback.print_exc()
        return False


def main():
    import shutil
    tmp = Path(__file__).resolve().parent / "_tmp_config"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    wh.APP_DIR = tmp
    wh.CONFIG_PATH = tmp / "config.json"
    wh.LOG_PATH = tmp / "helper.log"
    global CALLS
    srv, port = start_server()
    global BASE
    base = f"http://127.0.0.1:{port}"
    BASE = base
    print(f"mock server: {base}")
    ok = True

    def cfg(**kw):
        defaults = dict(endpoint=base, model="deepseek-flash",
                        decide_model="deepseek-flash",
                        decide_fallback="deepseek-v4-pro", search_count=5,
                        temperature=0.2, api_key="sk-test")
        defaults.update(kw)
        return wh.Config(**defaults)

    def t_roundtrip():
        CALLS.clear()
        jpeg = wh.encode_jpeg(make_image(), max_edge=800)
        ans = wh.solve(jpeg, cfg())
        assert (ans.index, ans.count) == (2, 3), (ans.index, ans.count)
        assert ans.option == "两轮", ans.option
        assert ans.used_web is False, "正常路径不该用搜索兜底"
        paths = [c[0] for c in CALLS]
        assert len(paths) == 2, paths
        assert paths.count("/v1/tools/search") == 0, paths
        assert paths.count("/anthropic/v1/messages") == 2, paths
        models = [c[3]["model"] for c in CALLS if c[0] == "/anthropic/v1/messages"]
        assert models == ["deepseek-flash", "deepseek-flash"], models
        assert ans.model == "deepseek-flash", ans.model
        assert CALLS[0][1] == "sk-test", CALLS[0][1]

    def t_abstain_to_backup_model():
        """主判模型说 0（没把握）→ 换备用判断模型，不加搜索。"""
        CALLS.clear()
        MODE["abstain"] = True
        MODE["abstain_calls"] = 0
        try:
            ans = wh.solve(wh.encode_jpeg(make_image()), cfg())
            assert (ans.index, ans.count) == (2, 3), (ans.index, ans.count)
            assert ans.used_web is False
            assert ans.model == "deepseek-v4-pro", ans.model
            models = [c[3]["model"] for c in CALLS if c[0] == "/anthropic/v1/messages"]
            assert models == ["deepseek-flash", "deepseek-flash",
                              "deepseek-v4-pro"], models
        finally:
            MODE["abstain"] = False

    def t_decide_fallback():
        """判断模型 404 时换下一个模型，不打断答题。"""
        CALLS.clear()
        MODE["no_pro"] = True
        try:
            ans = wh.solve(wh.encode_jpeg(make_image()),
                           cfg(decide_model="deepseek-v4-pro"))
            assert (ans.index, ans.count) == (2, 3), (ans.index, ans.count)
            assert ans.model == "deepseek-flash", ans.model
            models = [c[3]["model"] for c in CALLS if c[0] == "/anthropic/v1/messages"]
            assert models == ["deepseek-flash", "deepseek-v4-pro",
                              "deepseek-flash"], models
        finally:
            MODE["no_pro"] = False

    def t_jpeg_limits():
        big = wh.encode_jpeg(make_image((4000, 3000)))
        from PIL import Image
        img = Image.open(BytesIO(big))
        assert max(img.size) == wh.IMAGE_MAX_EDGE, img.size
        small = wh.encode_jpeg(make_image((320, 200)))
        assert Image.open(BytesIO(small)).size == (320, 200)

    def t_search_query():
        q = wh.Question(
            text="《红楼梦》的作者是[填空]，他是清代作家，生活在十八世纪中期",
            options=["曹雪芹", "罗贯中", "施耐庵", "吴承恩"],
        )
        query = q.search_query()
        assert 1 <= len(query) <= 128, len(query)
        assert "曹雪芹" in query, query
        assert "[填空]" not in query

        # 非填空题也要带上选项，否则「哪位/哪个」这类题会搜到题干没提的人
        q2 = wh.Question(text="哪位著名作曲家去世时演奏了莫扎特的《安魂曲》？",
                         options=["舒曼", "海顿"])
        query2 = q2.search_query()
        assert "舒曼" in query2 and "海顿" in query2, query2

    def t_auth_error():
        MODE["auth"] = 401
        try:
            wh.solve(wh.encode_jpeg(make_image()), cfg())
        except wh.ApiError as exc:
            assert "API Key" in str(exc), exc
        else:
            raise AssertionError("401 应该抛错")
        finally:
            MODE["auth"] = 200

    def t_empty_search():
        """搜索挂了不该影响答题：知识直答已经给出答案。"""
        MODE["search_empty"] = True
        try:
            ans = wh.solve(wh.encode_jpeg(make_image()), cfg())
            assert (ans.index, ans.count) == (2, 3), (ans.index, ans.count)
            assert ans.used_web is False
        finally:
            MODE["search_empty"] = False

    def t_bad_index():
        MODE["bad_index"] = True
        try:
            wh.solve(wh.encode_jpeg(make_image()), cfg())
        except wh.ApiError as exc:
            assert "超出选项数" in str(exc), exc
        else:
            raise AssertionError("越界序号应该抛错")
        finally:
            MODE["bad_index"] = False

    def t_endpoint_guard():
        for bad in ("http://api.deepseek.com", "ftp://x", "https://api.deepseek.com?a=1"):
            try:
                wh._validate_endpoint(bad)
            except wh.ApiError:
                continue
            raise AssertionError(f"{bad} 应该被拒绝")

    def t_dpapi():
        secret = "sk-abcdef1234567890"
        stored = wh.protect_key(secret)
        assert secret not in stored
        assert wh.unprotect_key(stored) == secret

    def t_truncate():
        CALLS.clear()
        MODE["truncate"] = True
        try:
            ans = wh.solve(wh.encode_jpeg(make_image()), cfg())
            assert ans.index == 2, ans.index
            paths = [c[0] for c in CALLS]
            assert paths.count("/anthropic/v1/messages") == 3, paths
        finally:
            MODE["truncate"] = False

    def t_payload_flags():
        CALLS.clear()
        wh.solve(wh.encode_jpeg(make_image()), cfg())
        for call in CALLS:
            if call[0] == "/anthropic/v1/messages":
                body = call[3]
                assert body.get("thinking") == {"type": "disabled"}, body.keys()
                assert "output_config" not in body, body.keys()

    def t_config_migration():
        path = wh.CONFIG_PATH
        path.write_text(json.dumps({"endpoint": "https://api.deepseek.com",
                                    "search_count": 5, "api_key": "",
                                    "fast_mode": True, "config_version": 1}),
                        encoding="utf-8")
        loaded = wh.Config.load()
        assert loaded.search_count == 3, loaded.search_count
        assert loaded.decide_model == "deepseek-flash", loaded.decide_model
        assert loaded.decide_fallback == "deepseek-v4-pro", loaded.decide_fallback
        assert loaded.config_version == 6, loaded.config_version
        assert loaded.ask_evidence is True, loaded.ask_evidence
        assert not hasattr(loaded, "fast_mode")
        path.unlink()

    def t_v12_config_upgrade():
        """1.2 的配置里判断模型是 V4 Pro，升级后换成 Flash 主判、Pro 备用。"""
        path = wh.CONFIG_PATH
        path.write_text(json.dumps({"model": "deepseek-flash",
                                    "decide_model": "deepseek-v4-pro",
                                    "config_version": 3, "api_key": ""}),
                        encoding="utf-8")
        loaded = wh.Config.load()
        assert loaded.decide_model == "deepseek-flash", loaded.decide_model
        assert loaded.decide_fallback == "deepseek-v4-pro", loaded.decide_fallback
        assert loaded.config_version == 6, loaded.config_version
        path.unlink()

    def t_old_decide_model():
        """更老的配置只有识图模型：判断模型补成 Flash，备用补成 V4 Pro。"""
        path = wh.CONFIG_PATH
        path.write_text(json.dumps({"model": "deepseek-flash", "api_key": ""}),
                        encoding="utf-8")
        loaded = wh.Config.load()
        assert loaded.model == "deepseek-flash", loaded.model
        assert loaded.decide_model == "deepseek-flash", loaded.decide_model
        assert loaded.decide_fallback == "deepseek-v4-pro", loaded.decide_fallback
        path.unlink()

    def t_region():
        import time as _t
        import tkinter as _tk

        root = _tk.Tk()
        root.withdraw()
        app = wh.App(root)
        root.update()
        app.pick_region()
        root.update()
        ov = app._selector
        assert ov.winfo_exists()
        canvas = ov.winfo_children()[0]
        canvas.event_generate("<ButtonPress-1>", x=40, y=60)
        canvas.event_generate("<B1-Motion>", x=440, y=360)
        canvas.event_generate("<ButtonRelease-1>", x=440, y=360)
        deadline = _t.time() + 2
        while _t.time() < deadline and app.cfg.region is None:
            root.update()
            _t.sleep(0.05)
        assert app.cfg.region == [40, 60, 400, 300], app.cfg.region
        assert not ov.winfo_exists(), "框选窗口没有关闭"
        assert root.state() == "normal", root.state()
        root.destroy()

    def t_diag():
        import time as _t
        import tkinter as _tk

        root = _tk.Tk()
        root.withdraw()
        app = wh.App(root)
        root.update()
        app.toggle_settings()
        app.key_entry.delete(0, "end")
        app.key_entry.insert(0, " sk-test ")
        app.endpoint_entry.delete(0, "end")
        app.endpoint_entry.insert(0, BASE)
        app.diagnose()
        content = ""
        deadline = _t.time() + 8
        while _t.time() < deadline:
            root.update()
            _t.sleep(0.05)
            if app.diag_text is not None:
                content = app.diag_text.get("1.0", "end")
                if "检查结束" in content:
                    break
        assert "① 网络连通" in content, content
        assert "② 鉴权与模型" in content, content
        assert "③ 搜索接口：正常" in content, content
        assert "太短" in content, content
        root.destroy()

    def t_grab():
        from PIL import ImageGrab
        img = ImageGrab.grab()
        assert img.width > 100 and img.height > 100, img.size

    def t_correction_builtin():
        """内置纠正表：题干问「细菌」，模型爱选真菌，实际答案是枯草杆菌。"""
        CALLS.clear()
        MODE["vision"] = ("QUESTION: 能够使梨和香蕉腐烂的细菌是？\n"
                          "OPTION1: 真菌\nOPTION2: 枯草杆菌")
        try:
            ans = wh.solve(wh.encode_jpeg(make_image()), cfg())
            assert (ans.index, ans.count) == (2, 2), (ans.index, ans.count)
            assert ans.option == "枯草杆菌", ans.option
            assert ans.corrected is True, ans
            assert ans.model == "纠正表", ans.model
            assert "真菌" in ans.note, ans.note
            # 命中纠正表就不再问判断模型，只花一次识图
            paths = [c[0] for c in CALLS]
            assert paths == ["/anthropic/v1/messages"], paths
        finally:
            MODE["vision"] = None

    def t_correction_daylight():
        """内置纠正表：北京昼长大于南京昼长只在春分到秋分之间，国庆节已过秋分。"""
        CALLS.clear()
        MODE["vision"] = ("QUESTION: 某一天，北京昼长大于南京昼长，则这一天可能是？\n"
                          "OPTION1: 国庆节\nOPTION2: 教师节")
        try:
            ans = wh.solve(wh.encode_jpeg(make_image()), cfg())
            assert (ans.index, ans.option) == (2, "教师节"), (ans.index, ans.option)
            assert ans.corrected is True, ans
            assert ans.model == "纠正表", ans.model
            assert "秋分" in ans.note, ans.note
            assert [c[0] for c in CALLS] == ["/anthropic/v1/messages"], CALLS
        finally:
            MODE["vision"] = None

    def t_correction_by_text():
        """纠正表认选项文字不认位置：选项顺序反过来也要指对。"""
        MODE["vision"] = ("QUESTION: 能够使梨和香蕉腐烂的细菌是?\n"
                          "OPTION1: 枯草杆菌\nOPTION2: 真菌")
        try:
            ans = wh.solve(wh.encode_jpeg(make_image()), cfg())
            assert (ans.index, ans.option) == (1, "枯草杆菌"), (ans.index, ans.option)
        finally:
            MODE["vision"] = None

    def t_correction_miss():
        """正确选项没出现在这次的选项里（可能识别成了别的题），就别用纠正表。"""
        CALLS.clear()
        MODE["vision"] = ("QUESTION: 能够使梨和香蕉腐烂的细菌是？\n"
                          "OPTION1: 链球菌\nOPTION2: 根瘤菌")
        try:
            ans = wh.solve(wh.encode_jpeg(make_image()), cfg())
            assert ans.corrected is False, ans
            assert (ans.index, ans.option) == (2, "根瘤菌"), (ans.index, ans.option)
            assert [c[0] for c in CALLS].count("/anthropic/v1/messages") == 2, CALLS
        finally:
            MODE["vision"] = None

    def t_correction_file():
        """自己的错题写在 corrections.json 里，不用改代码。"""
        path = wh.APP_DIR / "corrections.json"
        path.write_text(json.dumps({"corrections": [{
            "question": "微信读书的每日一答每天可以答几轮",
            "answer": "三轮",
            "note": "自测自定义条目",
        }]}, ensure_ascii=False), encoding="utf-8")
        try:
            CALLS.clear()
            ans = wh.solve(wh.encode_jpeg(make_image()), cfg())
            assert ans.corrected is True, ans
            assert (ans.index, ans.option) == (3, "三轮"), (ans.index, ans.option)
            assert ans.note == "自测自定义条目", ans.note
            assert [c[0] for c in CALLS] == ["/anthropic/v1/messages"], CALLS
        finally:
            path.unlink()

    def t_correction_bad_file():
        """纠正表写坏了只记日志，不能把答题拖垮。"""
        path = wh.APP_DIR / "corrections.json"
        path.write_text("{ 这不是 JSON", encoding="utf-8")
        try:
            ans = wh.solve(wh.encode_jpeg(make_image()), cfg())
            assert ans.corrected is False, ans
            assert ans.index == 2, ans.index
        finally:
            path.unlink()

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

    def t_category_guard_sent():
        """判断提示词里要带上「限定词/分类」核对规则。"""
        CALLS.clear()
        wh.solve(wh.encode_jpeg(make_image()), cfg())
        prompts = [c[3]["messages"][0]["content"] for c in CALLS
                   if c[0] == "/anthropic/v1/messages"]
        texts = [p for p in prompts if isinstance(p, str)]
        assert any("细菌" in p and "真菌" in p and "限定词" in p for p in texts), texts
        assert any("昼夜长短" in p and "秋分" in p for p in texts), texts

    def t_evidence_prompt():
        """默认先写依据：提示词里要带「依据」，且 max_tokens 给够。"""
        CALLS.clear()
        wh.solve(wh.encode_jpeg(make_image()), cfg())
        decide = [c for c in CALLS if c[0] == "/anthropic/v1/messages"
                  and isinstance(c[3]["messages"][0]["content"], str)]
        assert len(decide) == 1, len(decide)
        body = decide[0][3]
        assert "依据" in body["messages"][0]["content"], body["messages"][0]["content"][-200:]
        assert body["max_tokens"] >= 400, body["max_tokens"]

    def t_evidence_off():
        """关掉「先写依据」就回到一句话作答，token 预算也降回去。"""
        CALLS.clear()
        wh.solve(wh.encode_jpeg(make_image()), cfg(ask_evidence=False))
        decide = [c for c in CALLS if c[0] == "/anthropic/v1/messages"
                  and isinstance(c[3]["messages"][0]["content"], str)]
        assert len(decide) == 1, len(decide)
        body = decide[0][3]
        assert "依据" not in body["messages"][0]["content"]
        assert "不要输出理由" in body["messages"][0]["content"]
        assert body["max_tokens"] == 100, body["max_tokens"]

    def t_evidence_takes_last_answer():
        """依据里提到别的选项时，要取最后一个 ANSWER=k。"""
        MODE["verbose"] = True
        try:
            ans = wh.solve(wh.encode_jpeg(make_image()), cfg())
            assert (ans.index, ans.option) == (2, "两轮"), (ans.index, ans.option)
        finally:
            MODE["verbose"] = False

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
        app.record_btn.invoke()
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
        app.last_answer = wh.Answer(
            index=1, count=2, option="开元时期",
            question="唐代设十道作为监察区是始于什么时期？",
            options=["开元时期", "贞观时期"], elapsed=1.9, transcribed="(略)")
        app.record_wrong_answer()
        root.update()
        app.last_answer = wh.Answer(
            index=2, count=2, option="两轮", question="另一道题？",
            options=["一轮", "两轮"], elapsed=1.0, transcribed="(略)")
        app.record_choice.set(2)
        app._save_record()
        root.update()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["corrections"][0]["question"] == "唐代设十道作为监察区是始于什么时期？", data
        root.destroy()
        path.unlink(missing_ok=True)

    def t_record_correction_wrong_shape():
        """能解析但结构不对（键名写错）也要先备份，不能把旧表清空。"""
        path = wh.corrections_path()
        path.write_text(
            json.dumps({"correction": [{"question": "旧条目", "answer": "甲"}]},
                       ensure_ascii=False),
            encoding="utf-8",
        )
        try:
            wh.record_correction("能够使梨和香蕉腐烂的细菌是", "枯草杆菌")
            assert list(path.parent.glob("corrections.json.bad-*")), "结构不对的文件没有备份"
            data = json.loads(path.read_text(encoding="utf-8"))
            assert data["corrections"][0]["answer"] == "枯草杆菌", data
        finally:
            path.unlink(missing_ok=True)
            for stray in path.parent.glob("corrections.json.bad-*"):
                stray.unlink()

    def t_record_correction_gbk_file():
        """GBK 之类的非 UTF-8 文件：同样备份后重建，不能报一句编码错就放弃。"""
        path = wh.corrections_path()
        path.write_bytes(
            '{"corrections": [{"question": "旧题", "answer": "甲"}]}'.encode("gbk")
        )
        try:
            wh.record_correction("能够使梨和香蕉腐烂的细菌是", "枯草杆菌")
            assert list(path.parent.glob("corrections.json.bad-*")), "GBK 文件没有备份"
            data = json.loads(path.read_text(encoding="utf-8"))
            assert data["corrections"][0]["answer"] == "枯草杆菌", data
        finally:
            path.unlink(missing_ok=True)
            for stray in path.parent.glob("corrections.json.bad-*"):
                stray.unlink()

    def t_record_preview_follows_key():
        """改了关键字，预览要跟着变；引号要按 JSON 转义，不能拼出坏样子。"""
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
        app.record_choice.set(2)
        app.record_key_entry.delete(0, "end")
        app.record_key_entry.insert(0, '他说"细菌"这类')
        app.record_key_entry.event_generate("<KeyRelease>")
        root.update()
        text = app.record_preview.cget("text")
        expected = json.dumps({"question": '他说"细菌"这类', "answer": "贞观时期"},
                              ensure_ascii=False)
        assert expected in text, text
        root.destroy()
        path.unlink(missing_ok=True)

    def t_record_window_near_main_and_fits():
        """弹窗贴着主窗出现，且长题干 + 4 个选项时也不裁掉预览。"""
        import tkinter as _tk

        path = wh.corrections_path()
        path.unlink(missing_ok=True)
        root = _tk.Tk()
        app = wh.App(root)
        root.geometry("+120+120")
        root.update()
        app.last_answer = wh.Answer(
            index=1, count=4, option="甲",
            question="某一天，北京昼长大于南京昼长，则这一天可能是？下面是补足到很长很长的题干，"
                     "用来把弹窗撑高，确认底部的预览不会被裁掉，也不会盖住主窗的状态栏提示。",
            options=["国庆节", "教师节", "中秋节", "元旦"], elapsed=1.9, transcribed="(略)")
        app.record_wrong_answer()
        root.update()
        win = app.record_win
        assert win.winfo_rootx() > 0 and win.winfo_rooty() > 0, (
            win.winfo_rootx(), win.winfo_rooty())
        preview = app.record_preview
        preview_bottom = preview.winfo_rooty() + preview.winfo_height()
        win_bottom = win.winfo_rooty() + win.winfo_height()
        assert preview_bottom <= win_bottom + 2, (preview_bottom, win_bottom)
        root.destroy()
        path.unlink(missing_ok=True)

    def t_record_single_window():
        """连点两次「记错题」只开一个窗，不会覆盖前一个窗的状态。"""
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
        first = app.record_win
        app.record_wrong_answer()
        root.update()
        assert app.record_win is first, "开了第二个窗"
        assert first.winfo_exists(), "第一个窗被关掉了"
        root.destroy()
        path.unlink(missing_ok=True)

    def t_cards_match_basic():
        """按关键词命中卡片。"""
        path = wh.cards_path()
        path.unlink(missing_ok=True)
        try:
            wh.save_card("xuelian", ["雪莲"], "雪莲花：按《汉语大词典》花为深红色。")
            q = wh.Question(text="雪莲花的花是什么颜色？", options=["深红色", "白色"])
            hits = wh.match_cards(q)
            assert len(hits) == 1 and hits[0]["id"] == "xuelian", hits
            assert wh.match_cards(
                wh.Question(text="世界第一大内海？", options=["里海", "地中海"])) == []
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
            assert hits[0]["id"] == "b", hits
        finally:
            path.unlink(missing_ok=True)

    def t_cards_bad_file():
        """卡片文件写坏：只记日志，判断照常（退回内置卡片）。"""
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
        """没命中时提示词必须与「关掉注入」时逐字一致。"""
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
            assert with_cards == without, (with_cards[-120:], without[-120:])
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

    def t_draft_parses_reply():
        """模型回了标准格式：解析出知识点和关键词。"""
        MODE["draft"] = True
        try:
            text, keys = wh.draft_card(
                wh.Question(text="雪莲花的花是什么颜色？", options=["深红色", "白色"]),
                "深红色", cfg())
            assert "深红色" in text, text
            assert keys[:2] == ["雪莲", "雪莲花"], keys
        finally:
            MODE["draft"] = False

    def t_draft_fallback():
        """生成草稿失败时降级成模板文案，弹窗照样能保存。"""
        import tkinter as _tk
        cards = wh.cards_path()
        corr = wh.corrections_path()
        cards.unlink(missing_ok=True)
        corr.unlink(missing_ok=True)
        root = _tk.Tk()
        root.withdraw()
        app = wh.App(root)
        root.update()
        app.last_answer = wh.Answer(index=1, count=2, option="甲",
                                    question="某道题的题干在这里", options=["甲", "乙"],
                                    elapsed=1.0, transcribed="(略)")
        app.record_wrong_answer()
        root.update()
        app.record_choice.set(2)          # 选完答案才会（异步）生成草稿
        deadline = time.time() + 5
        while time.time() < deadline and not app.record_text_widget.get("1.0", "end").strip():
            root.update()
            time.sleep(0.05)
        text = app.record_text_widget.get("1.0", "end").strip()
        assert "→" in text, text
        app._save_record()
        root.update()
        assert corr.exists(), "纠正表没写"
        root.destroy()
        corr.unlink(missing_ok=True)

    def t_record_writes_card():
        """记错题时填了关键词，就同时写一张卡片。"""
        import tkinter as _tk
        cards = wh.cards_path()
        corr = wh.corrections_path()
        cards.unlink(missing_ok=True)
        corr.unlink(missing_ok=True)
        root = _tk.Tk()
        root.withdraw()
        app = wh.App(root)
        root.update()
        app.last_answer = wh.Answer(
            index=2, count=2, option="白色", question="雪莲花的花是什么颜色？",
            options=["深红色", "白色"], elapsed=1.0, transcribed="(略)")
        app.record_wrong_answer()
        root.update()
        app.record_choice.set(1)
        root.update()
        app.record_keys_var.set("雪莲、雪莲花")
        app.record_text_widget.delete("1.0", "end")
        app.record_text_widget.insert("1.0", "雪莲花：按《汉语大词典》花为深红色。")
        app._save_record()
        root.update()
        data = json.loads(cards.read_text(encoding="utf-8"))
        assert data["cards"][0]["keys"] == ["雪莲", "雪莲花"], data
        assert "深红色" in data["cards"][0]["text"], data
        root.destroy()
        cards.unlink(missing_ok=True)
        corr.unlink(missing_ok=True)

    def t_record_no_keys_no_card():
        """关键词留空：只写纠正表，不产卡片。"""
        import tkinter as _tk
        cards = wh.cards_path()
        corr = wh.corrections_path()
        cards.unlink(missing_ok=True)
        corr.unlink(missing_ok=True)
        root = _tk.Tk()
        root.withdraw()
        app = wh.App(root)
        root.update()
        app.last_answer = wh.Answer(index=1, count=2, option="甲",
                                    question="某道题的题干在这里", options=["甲", "乙"],
                                    elapsed=1.0, transcribed="(略)")
        app.record_wrong_answer()
        root.update()
        app.record_choice.set(2)
        root.update()
        app.record_keys_var.set("")
        app._save_record()
        root.update()
        assert not cards.exists(), "关键词为空却写了卡片"
        assert corr.exists(), "纠正表没写"
        root.destroy()
        corr.unlink(missing_ok=True)

    def t_draft_is_async():
        """点选项时不能卡住界面：慢的草稿请求要放到线程里。"""
        import tkinter as _tk
        import time as _t
        cards = wh.cards_path()
        corr = wh.corrections_path()
        cards.unlink(missing_ok=True)
        corr.unlink(missing_ok=True)
        cfg_path = wh.CONFIG_PATH
        cfg_path.write_text(json.dumps({
            "endpoint": BASE, "api_key": "sk-test", "cards_inject": True,
            "config_version": 6}), encoding="utf-8")
        MODE["draft"] = True
        MODE["draft_delay"] = 0.6
        try:
            root = _tk.Tk()
            root.withdraw()
            app = wh.App(root)
            root.update()
            app.last_answer = wh.Answer(index=2, count=2, option="白色",
                                        question="雪莲花的花是什么颜色？",
                                        options=["深红色", "白色"], elapsed=1.0,
                                        transcribed="(略)")
            app.record_wrong_answer()
            root.update()
            started = _t.time()
            app.record_choice.set(1)
            elapsed = _t.time() - started
            assert elapsed < 0.3, f"点选项阻塞了 {elapsed:.2f}s"
            deadline = _t.time() + 5
            while _t.time() < deadline and not app.record_text_widget.get("1.0", "end").strip():
                root.update()
                _t.sleep(0.05)
            assert "深红色" in app.record_text_widget.get("1.0", "end"), "草稿没异步填回来"
            root.destroy()
        finally:
            MODE["draft"] = False
            MODE["draft_delay"] = 0.0
            corr.unlink(missing_ok=True)
            cfg_path.unlink(missing_ok=True)

    def t_card_id_not_truncated():
        """前 12 字相同的两道题不能算出同一个卡片 id。"""
        a = wh.card_id_for("下列各句中，关于……正确的一项是：第一题的具体内容")
        b = wh.card_id_for("下列各句中，关于……正确的一项是：第二题的具体内容")
        assert a != b, (a, b)

    def t_cards_reject_ascii_and_short():
        """英文两字符和单字都不能当关键词。"""
        for bad in (["AB"], ["雪"]):
            try:
                wh.save_card("bad", bad, "文案")
            except ValueError as exc:
                assert "关键词" in str(exc), exc
            else:
                raise AssertionError(f"{bad} 应该被拒绝")

    def t_builtin_cards_keys_narrow():
        """内置卡片的关键词不能太宽（会命中无关题）。"""
        for card in wh.BUILTIN_CARDS:
            for key in card["keys"]:
                assert key not in ("王孙", "冶铁", "雪", "煤"), (card["id"], key)

    def t_cards_bad_structure_backup():
        """能解析但结构不对的卡片文件：保存前先备份。"""
        path = wh.cards_path()
        path.write_text(json.dumps({"cards": 5}), encoding="utf-8")
        try:
            wh.save_card("ok", ["雪莲"], "文案")
            assert list(path.parent.glob("knowledge_cards.json.bad-*")), "结构不对没备份"
            data = json.loads(path.read_text(encoding="utf-8"))
            assert data["cards"][0]["id"] == "ok", data
        finally:
            path.unlink(missing_ok=True)
            for stray in path.parent.glob("knowledge_cards.json.bad-*"):
                stray.unlink()

    def t_record_invalid_keys_keeps_dialog():
        """关键词全是无效短词时，弹窗别关、已敲的正文别丢。"""
        import tkinter as _tk
        cards = wh.cards_path()
        corr = wh.corrections_path()
        cards.unlink(missing_ok=True)
        corr.unlink(missing_ok=True)
        root = _tk.Tk()
        root.withdraw()
        app = wh.App(root)
        root.update()
        app.last_answer = wh.Answer(index=1, count=2, option="甲",
                                    question="某道题的题干在这里", options=["甲", "乙"],
                                    elapsed=1.0, transcribed="(略)")
        app.record_wrong_answer()
        root.update()
        app.record_choice.set(2)
        root.update()
        app.record_keys_var.set("雪")
        app.record_text_widget.delete("1.0", "end")
        app.record_text_widget.insert("1.0", "用户敲的正文")
        app._save_record()
        root.update()
        assert app.record_win.winfo_exists(), "弹窗被关掉了"
        assert not corr.exists(), "整条都不该写"
        assert "关键词" in app.status.cget("text"), app.status.cget("text")
        root.destroy()

    def t_cards_inject_string_false():
        """config.json 里写 "cards_inject": "false" 也要能关掉。"""
        path = wh.CONFIG_PATH
        path.write_text(json.dumps({"cards_inject": "false", "config_version": 6,
                                    "endpoint": "https://api.deepseek.com", "api_key": ""}),
                        encoding="utf-8")
        try:
            loaded = wh.Config.load()
            assert loaded.cards_inject is False, loaded.cards_inject
        finally:
            path.unlink(missing_ok=True)

    def t_ui():
        import tkinter as tk
        wh._enable_dpi_awareness()
        root = tk.Tk()
        root.withdraw()
        app = wh.App(root)
        root.update()
        assert app.answer_label.cget("text") == "？"
        app._set_busy(True)
        assert str(app.primary.cget("state")) == "disabled"
        app._set_busy(False)
        app.answer_label.config(text="第 2 个")
        app.toggle_settings()
        root.update()
        app.toggle_settings()
        root.destroy()

    for name, fn in [
        ("三阶段完整链路", t_roundtrip),
        ("没把握换备用模型", t_abstain_to_backup_model),
        ("判断模型 404 回退", t_decide_fallback),
        ("纠正表命中内置错题", t_correction_builtin),
        ("纠正表命中昼长题", t_correction_daylight),
        ("纠正表按选项文字匹配", t_correction_by_text),
        ("纠正表选项对不上就不管", t_correction_miss),
        ("纠正表自定义文件", t_correction_file),
        ("纠正表文件写坏", t_correction_bad_file),
        ("记错题写入新条目", t_record_correction_new),
        ("记错题同题更新", t_record_correction_update),
        ("记错题旧文件写坏", t_record_correction_bad_file),
        ("记错题关键字太短", t_record_correction_short_key),
        ("记错题立刻生效", t_record_correction_hits),
        ("记错题按钮写入", t_record_button),
        ("记错题用开窗快照", t_record_uses_snapshot),
        ("记错题结构不对先备份", t_record_correction_wrong_shape),
        ("记错题GBK文件先备份", t_record_correction_gbk_file),
        ("记错题预览跟着关键字", t_record_preview_follows_key),
        ("记错题弹窗贴主窗", t_record_window_near_main_and_fits),
        ("记错题只开一个窗", t_record_single_window),
        ("卡片命中", t_cards_match_basic),
        ("卡片命中上限", t_cards_match_limit),
        ("卡片文件写坏", t_cards_bad_file),
        ("卡片用户覆盖内置", t_cards_user_override),
        ("卡片拒绝短关键词", t_cards_reject_short_key),
        ("卡片注入提示词", t_cards_prompt_injected),
        ("卡片未命中不改提示词", t_cards_prompt_unchanged),
        ("卡片开关可关", t_cards_switch_off),
        ("草稿解析", t_draft_parses_reply),
        ("草稿降级", t_draft_fallback),
        ("记错题写卡片", t_record_writes_card),
        ("记错题留空关键词", t_record_no_keys_no_card),
        ("草稿异步不卡界面", t_draft_is_async),
        ("卡片 id 不截断", t_card_id_not_truncated),
        ("卡片拒绝过宽关键词", t_cards_reject_ascii_and_short),
        ("内置卡片关键词够窄", t_builtin_cards_keys_narrow),
        ("卡片结构不对先备份", t_cards_bad_structure_backup),
        ("无效关键词保留弹窗", t_record_invalid_keys_keeps_dialog),
        ("字符串 false 能关卡片", t_cards_inject_string_false),
        ("提示词带限定词规则", t_category_guard_sent),
        ("默认先写依据", t_evidence_prompt),
        ("关掉先写依据", t_evidence_off),
        ("取最后一个答案", t_evidence_takes_last_answer),
        ("图片缩放与 JPEG 编码", t_jpeg_limits),
        ("搜索 query 带选项", t_search_query),
        ("401 提示", t_auth_error),
        ("搜索失败不影响答题", t_empty_search),
        ("答案序号越界", t_bad_index),
        ("根地址校验", t_endpoint_guard),
        ("API Key DPAPI 加密", t_dpapi),
        ("请求体统一关思考", t_payload_flags),
        ("老配置升级", t_config_migration),
        ("1.2 配置升级", t_v12_config_upgrade),
        ("补判断模型", t_old_decide_model),
        ("截断自动重试", t_truncate),
        ("诊断报告", t_diag),
        ("框选区域", t_region),
        ("屏幕截取", t_grab),
        ("界面构建", t_ui),
    ]:
        ok = check(name, fn) and ok

    srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)
    print("\n全部通过" if ok else "\n有失败项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
