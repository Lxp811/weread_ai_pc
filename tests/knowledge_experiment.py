#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""错题本泛化实验：把错题压成知识点注入判断提示词，看能不能救「新问法」的题。

三种模式：

  base     现状：不注入任何错题
  cards    全量清单：13 条知识点全塞进提示词（每题都带）
  matched  相关注入：题干命中某条卡片的关键词，才注入那一条

量两件事：

  1. 18 道「新问法」探针题（6 个知识点 × 3 种问法）能不能答对；
  2. 41 道原有回归题会不会被清单带偏（误伤）。

会真实调用 DeepSeek，手动跑：

    python tests/knowledge_experiment.py
    python tests/knowledge_experiment.py --repeats-probe 2 --repeats-reg 1
"""

import argparse
import json
import statistics
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import weread_helper as wh  # noqa: E402


def expand_orders(probes):
    """每道题跑正序和倒序两遍：正确答案一个在前、一个在后。

    真实题库的选项顺序是随机的，只测「正确答案在第一个」会把位置偏差算成能力。
    """
    out = []
    for item in probes:
        out.append(item)
        flipped = dict(item)
        flipped["id"] = item["id"] + "·倒序"
        flipped["options"] = list(reversed(item["options"]))
        out.append(flipped)
    return out


def load_probe():
    data = json.loads((HERE / "knowledge_probe.json").read_text(encoding="utf-8"))
    return data["cards"], data["probes"]


def load_regression():
    return json.loads((HERE / "qa_regression.json").read_text(encoding="utf-8"))["items"]


def cards_for(item, cards):
    """matched 模式下：题干里出现这张卡片的关键词，就算相关。"""
    text = wh.clean(item["question"])
    return [card for card in cards if any(key in text for key in card["keys"])]


def build_prompt(item, cards):
    options = "\n".join(
        f"OPTION{i}: {wh.clean(o)}" for i, o in enumerate(item["options"], 1)
    )
    how = wh.EVIDENCE_HOW.format(count=len(item["options"]))
    if cards:
        listed = "\n".join(f"- {card['text']}" for card in cards)
        how = (
            "下面是你以前答错过的题的要点，只当提醒；和本题无关就忽略，别被它带偏：\n"
            f"{listed}\n\n"
        ) + how
    return wh.DECIDE_TEMPLATE.format(
        question=wh.clean(item["question"]),
        options=options,
        guard=wh.CATEGORY_GUARD,
        how=how,
    )


def ask(cfg, prompt):
    """一次判断调用，429/超时重试两次；返回 (序号, 耗时)。"""
    url = cfg.endpoint.rstrip("/") + "/anthropic/v1/messages"
    headers = {"x-api-key": cfg.api_key.strip(), "anthropic-version": "2023-06-01"}
    started = time.time()
    last = ""
    for attempt in range(3):
        try:
            payload = wh._model_payload(cfg, prompt, 400, model=cfg.decide_model)
            text = wh._post_text(url, headers, payload, timeout=40)
            return wh._answer_index(text) or 0, time.time() - started
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
            if "429" in last or "超时" in last or "Too Many" in last:
                time.sleep(1.5 * (attempt + 1))
                continue
            break
    return 0, time.time() - started


def run_one(item, mode, cards, cfg):
    injected = []
    if mode == "cards":
        injected = list(cards)
    elif mode == "matched":
        injected = cards_for(item, cards)
    prompt = build_prompt(item, injected)
    index, elapsed = ask(cfg, prompt)
    chosen = item["options"][index - 1] if 1 <= index <= len(item["options"]) else ""
    return {
        "id": item["id"],
        "mode": mode,
        "index": index,
        "chosen": chosen,
        "correct": bool(chosen) and wh.normalize_key(chosen) == wh.normalize_key(item["answer"]),
        "injected": [card["id"] for card in injected],
        "elapsed": elapsed,
    }


def summarize(rows, label, by_card=None):
    print(f"\n{label}")
    print(f"{'模式':<10}{'对':>6}{'错':>6}{'全对率':>9}{'平均耗时':>10}{'中位耗时':>10}")
    for mode in ("base", "cards", "matched"):
        subset = [r for r in rows if r["mode"] == mode]
        if not subset:
            continue
        hit = sum(1 for r in subset if r["correct"])
        elapsed = [r["elapsed"] for r in subset]
        print(f"{mode:<10}{hit:>6}{len(subset) - hit:>6}{hit / len(subset) * 100:>8.1f}%"
              f"{statistics.mean(elapsed):>9.2f}s{statistics.median(elapsed):>9.2f}s")
    if by_card:
        print(f"\n{'知识点':<12}" + "".join(f"{m:>10}" for m in ("base", "cards", "matched")))
        for card_id in by_card:
            line = f"{card_id:<12}"
            for mode in ("base", "cards", "matched"):
                subset = [r for r in rows if r["mode"] == mode and r["id"].startswith(card_id)]
                hit = sum(1 for r in subset if r["correct"])
                line += f"{f'{hit}/{len(subset)}' if subset else '-':>10}"
            print(line)


def main():
    parser = argparse.ArgumentParser(description="错题知识点注入实验")
    parser.add_argument("--repeats-probe", type=int, default=4)
    parser.add_argument("--repeats-reg", type=int, default=2)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--out", default=str(Path(tempfile.gettempdir()) / "weread_knowledge_result.json"))
    args = parser.parse_args()

    cards, probes = load_probe()
    probe_items = expand_orders(probes)
    regression = load_regression()
    cfg = wh.Config.load()
    if not cfg.api_key.strip():
        raise SystemExit("没有 API Key：先在程序里填好 Key 再跑")

    jobs = []
    for repeat in range(args.repeats_probe):
        for mode in ("base", "cards", "matched"):
            for item in probe_items:
                jobs.append(("probe", item, mode))
    for repeat in range(args.repeats_reg):
        for mode in ("base", "cards"):
            for item in regression:
                jobs.append(("reg", item, mode))

    print(f"探针 {len(probes)} 题 × 正倒序 2 种 × 3 模式 × {args.repeats_probe} 轮 + "
          f"回归 {len(regression)} 题 × 2 模式 × {args.repeats_reg} 轮 = {len(jobs)} 个样本")
    print(f"判断模型 {cfg.decide_model}，卡片 {len(cards)} 条")

    lock = threading.Lock()
    done = [0]
    rows = {"probe": [], "reg": []}

    def work(job):
        kind, item, mode = job
        try:
            row = run_one(item, mode, cards, cfg)
        except Exception as exc:  # noqa: BLE001
            row = {"id": item["id"], "mode": mode, "index": 0, "chosen": "",
                   "correct": False, "injected": [],
                   "elapsed": 0.0, "error": f"{type(exc).__name__}: {exc}"}
        with lock:
            rows[kind].append(row)
            done[0] += 1
            if done[0] % 40 == 0:
                print(f"  进度 {done[0]}/{len(jobs)}")
        return row

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(work, jobs))

    summarize(rows["probe"], f"探针题（{len(probes)} 道新问法 × 正倒序，各 {args.repeats_probe} 轮）",
              by_card=[card["id"] for card in cards if any(
                  p["card"] == card["id"] for p in probes)])

    print(f"\n{'模式':<10}{'正确项在前':>12}{'正确项在后':>12}   ← 位置偏差")
    for mode in ("base", "cards", "matched"):
        fwd = [r for r in rows["probe"] if r["mode"] == mode and not r["id"].endswith("·倒序")]
        rev = [r for r in rows["probe"] if r["mode"] == mode and r["id"].endswith("·倒序")]
        cell = []
        for subset in (fwd, rev):
            hit = sum(1 for r in subset if r["correct"])
            cell.append(f"{hit}/{len(subset)}" if subset else "-")
        print(f"{mode:<10}{cell[0]:>12}{cell[1]:>12}")

    summarize(rows["reg"], f"回归题（{len(regression)} 道原有题，各 {args.repeats_reg} 轮，看误伤）")

    print("\n探针题答错明细（前 30 条）：")
    wrong = [r for r in rows["probe"] if not r["correct"]]
    for row in sorted(wrong, key=lambda r: (r["id"], r["mode"]))[:30]:
        print(f"  {row['mode']:<8}{row['id']:<16}选了「{row['chosen'] or '(空)'}」"
              f"注入 {row['injected'] or '无'}")

    payload = {"probe": rows["probe"], "reg": rows["reg"],
               "repeats_probe": args.repeats_probe, "repeats_reg": args.repeats_reg}
    Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n原始结果：{args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
