#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线单测：tg_pull_workflow 队列读写（不连 Telegram）。"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import tg_pull_workflow as wf  # noqa: E402

q = os.path.join(HERE, "test_queue.jsonl")
r = os.path.join(HERE, "test_results.jsonl")
for p in (q, r):
    if os.path.exists(p):
        os.remove(p)

# 1) 空队列
assert wf.load_queue(q) == [], "空文件应返回 []"

# 2) 建两条任务
t1 = wf.make_task("@srcgroup", "@mytarget", 30, dry_run=True, created_by="unit")
t2 = wf.make_task("t.me/+AbCdEfGhIjK", "@mytarget", 10, dry_run=False, created_by="unit2")
assert t1["id"].startswith("2") and "-" in t1["id"] and len(t1["id"]) == 21, t1["id"]
assert t1["status"] == "pending" and t1["limit"] == 30 and t1["dry_run"] is True
assert t2["limit"] == 10 and t2["dry_run"] is False
assert t1["id"] != t2["id"]

# 3) 落盘 + 读回
wf.save_queue(q, [t1, t2])
got = wf.load_queue(q)
assert len(got) == 2 and got[0]["source"] == "@srcgroup" and got[1]["target"] == "@mytarget"
assert got[0]["created_by"] == "unit"

# 4) append_result
wf.append_result(r, {"id": t1["id"], "status": "done", "ok": 3})
wf.append_result(r, {"id": t2["id"], "status": "failed", "error": "x"})
lines = [l for l in open(r, encoding="utf-8").read().splitlines() if l.strip()]
assert len(lines) == 2 and '"ok": 3' in lines[0]

# 5) safe_name
assert wf.safe_name("https://t.me/Some_Group") == "Some_Group"
assert wf.safe_name("t.me/+AbC d") == "_AbC_d"
assert wf.safe_name("") == "src"

# 6) 非法行跳过
with open(q, "a", encoding="utf-8") as f:
    f.write("not-json-line\n\n")
assert len(wf.load_queue(q)) == 2

# 7) update_task: 按 id 改状态，且不丢另一条
wf.update_task(q, t1["id"], {"status": "done", "finished_at": "2026-12-28 01:02:03"})
q2 = wf.load_queue(q)
assert q2[0]["status"] == "done" and q2[1]["status"] == "pending"
assert q2[0]["finished_at"] == "2026-12-28 01:02:03" and q2[0]["source"] == "@srcgroup"

# 8) pick_pending: 只剩 1 条 pending
pend = wf.pick_pending(q)
assert len(pend) == 1 and pend[0]["id"] == t2["id"]

# 9) update_task 对不存在的 id 不破坏队列
wf.update_task(q, "no-such-id", {"status": "x"})
assert len(wf.load_queue(q)) == 2

print("UNIT_OK", "id_len=", len(t1["id"]), "tasks=", len(got), "results=", len(lines), "pending_left=", len(pend))

for p in (q, r):
    if os.path.exists(p):
        os.remove(p)
