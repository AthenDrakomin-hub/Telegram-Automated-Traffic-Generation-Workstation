#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨模块离线集成单测：bot 入队 → workflow 读队列/改状态 → bot 回显。不连 Telegram。"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import tg_pull_bot as bot  # noqa: E402
import tg_pull_workflow as wf  # noqa: E402

with tempfile.TemporaryDirectory() as td:
    q = os.path.join(td, "tasks", "queue.jsonl")
    r = os.path.join(td, "tasks", "results.jsonl")
    admins = {777}

    # 1) bot 入队两条
    rep1 = bot.handle_command("/pull @source_a @target_b 15 dryrun", 777, admins, q, r)
    rep2 = bot.handle_command("/pull t.me/+AbCdEfGhIjK @target_b 8", 777, admins, q, r)
    assert "已入队" in rep1 and "已入队" in rep2, (rep1, rep2)

    # 2) workflow 侧能读到两条 pending
    tasks = wf.load_queue(q)
    assert len(tasks) == 2, tasks
    assert tasks[0]["source"] == "@source_a" and tasks[0]["target"] == "@target_b"
    assert tasks[0]["limit"] == 15 and tasks[0]["dry_run"] is True
    assert tasks[1]["source"] == "t.me/+AbCdEfGhIjK" and tasks[1]["dry_run"] is False
    pend = wf.pick_pending(q)
    assert len(pend) == 2 and all(t["status"] == "pending" for t in pend)

    # 3) 模拟 worker：task1 running → done，写 results；task2 failed
    t1, t2 = tasks
    wf.update_task(q, t1["id"], {"status": "running", "started_at": "2026-12-28 01:00:00"})
    assert wf.load_queue(q)[0]["status"] == "running"
    wf.update_task(q, t1["id"], {"status": "done", "finished_at": "2026-12-28 01:01:00"})
    wf.append_result(r, {"id": t1["id"], "source": t1["source"], "target": t1["target"], "status": "done",
                         "dry_run": True, "scraped": 12, "candidates": 12, "ok": 0, "fail": 0, "skip": 12,
                         "reasons": {"dry_run": 12}, "finished": "2026-12-28 01:01:00"})
    wf.update_task(q, t2["id"], {"status": "failed", "error": "RuntimeError: 当前账号不是目标群管理员",
                                 "finished_at": "2026-12-28 01:02:00"})
    wf.append_result(r, {"id": t2["id"], "source": t2["source"], "target": t2["target"], "status": "failed",
                         "error": "RuntimeError: 当前账号不是目标群管理员", "finished": "2026-12-28 01:02:00"})

    # 4) bot 侧 /status 与 /results 能看到
    st = bot.handle_command("/status", 777, admins, q, r)
    assert "队列: 总 2" in st and "done 1" in st and "failed 1" in st, st
    assert "pending 0" in st, st
    assert "执行结果共 2 条" in st and "failed" in st, st
    rs = bot.handle_command("/results 5", 777, admins, q, r)
    assert "最近 2 条" in rs and "failed" in rs and "RuntimeError" in rs, rs

    # 5) workflow 看到无 pending
    assert wf.pick_pending(q) == []

    # 6) 取消：bot 入队后 /cancel，workflow 侧 status == cancelled
    rep3 = bot.handle_command("/pull @source_a @target_c 5", 777, admins, q, r)
    tid = rep3.split("已入队: ")[1].split("\n")[0].strip()
    assert "已取消" in bot.handle_command(f"/cancel {tid}", 777, admins, q, r)
    tasks = wf.load_queue(q)
    assert len(tasks) == 3 and tasks[2]["status"] == "cancelled"
    assert wf.pick_pending(q) == []

    # 7) bot 写的文件 workflow 能读（utf-8 无 BOM），workflow 写的文件 bot 也能读
    with open(q, "rb") as f:
        head = f.read(3)
    assert head != b"\xef\xbb\xbf", "队列文件不应带 BOM"

print("INTEGRATION_OK")
