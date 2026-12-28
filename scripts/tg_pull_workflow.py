#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tg_pull_workflow.py — 「给源群 → 自动抓成员 → 自动拉进目标群」一体化工作流（Telethon 用户账号）

单次执行:
  python scripts/tg_pull_workflow.py --source "@srcgroup" --target "@mytarget" --limit 30 --dry-run
  python scripts/tg_pull_workflow.py --source "t.me/+HASH" --target "@mytarget" --limit 30

队列消费（配合 tg_pull_bot.py 控制端；bot 只负责收命令入队，执行仍由本脚本的用户账号完成）:
  python scripts/tg_pull_workflow.py --queue tasks/queue.jsonl
  python scripts/tg_pull_workflow.py --queue tasks/queue.jsonl --once
  python scripts/tg_pull_workflow.py --queue tasks/queue.jsonl --list-queue     # 只看队列，不连 Telegram

流程:
  1) 解析源群（@username / t.me/xxx / t.me/+hash）→ 未加入则自动加入（--no-join 可关）
  2) iter_participants(aggressive=True) 抓成员 → data/members_*.csv（user_id 去重、append）
  3) 解析目标群，校验当前账号是否为管理员 / 有邀请权限
  4) 逐个邀请：超级群/频道 InviteToChannelRequest；普通群 AddChatUserRequest
     限速（min~max 延迟）、每日上限（按 logs/invite_state.jsonl 当天 ok 数）、
     FloodWait 自动等待、PeerFlood 停止、各类隐私限制记为失败状态
  5) 落盘 logs/pull_reports/pull_*.json + logs/invite_state.jsonl

依赖: pip install telethon
凭据: TELEGRAM_API_ID / TELEGRAM_API_HASH（https://my.telegram.org/apps）
"""
import argparse
import asyncio
import csv
import json
import os
import random
import re
import sys
import uuid
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from telethon import errors
    from telethon.tl.functions.channels import JoinChannelRequest
    from telethon.tl.functions.messages import ImportChatInviteRequest
    from telethon.tl.types import Channel, Chat, ChatInvite, ChatInviteAlready, ChatInvitePeek, User
except ImportError:
    sys.exit("缺少依赖: pip install telethon")

from tg_member_tool import (
    MEMBER_FIELDS, append_state, entity_title, invite_hash, invite_user,
    iter_participants_retry, load_api, load_seen_ids, load_state, log,
    make_client, read_csv_rows, resolve_peer,
)


# --------------------------------------------------------------------------- #
# 队列工具
# --------------------------------------------------------------------------- #
def make_task(source: str, target: str, limit: int = 30, dry_run: bool = False, created_by: str = "") -> dict:
    return {
        "id": datetime.now().strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6],
        "source": source, "target": target, "limit": int(limit), "dry_run": bool(dry_run),
        "status": "pending", "created_by": created_by,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "error": "",
    }


def load_queue(path: str) -> list:
    if not os.path.exists(path):
        return []
    out = []
    with open(path, "r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


def save_queue(path: str, tasks: list) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for t in tasks:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")


def append_result(path: str, rec: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def update_task(path: str, task_id: str, fields: dict) -> None:
    """按 id 更新队列里的一条任务：先重读再写回（避免覆盖 bot 期间新追加的任务）。"""
    tasks = load_queue(path)
    for t in tasks:
        if t.get("id") == task_id:
            t.update(fields)
    save_queue(path, tasks)


def safe_name(s: str) -> str:
    s = s.replace("https://t.me/", "").replace("http://t.me/", "").replace("t.me/", "")
    return re.sub(r"[^A-Za-z0-9_\-]+", "_", s)[:40] or "src"


# --------------------------------------------------------------------------- #
# 步骤 1：源群（未加入则自动加入）
# --------------------------------------------------------------------------- #
async def ensure_source(client, source: str, allow_join: bool = True):
    ent = await resolve_peer(client, source)
    if isinstance(ent, (Channel, Chat)):
        if allow_join and isinstance(ent, Channel):
            try:
                await client(JoinChannelRequest(ent))
                log(f"已加入源群: {entity_title(ent)}")
            except errors.UserAlreadyParticipantError:
                pass
            except Exception as e:  # 私密群/需审批等情况
                log(f"加入源群返回异常（继续尝试抓取）: {type(e).__name__}: {e}")
        return ent
    if isinstance(ent, (ChatInvite, ChatInvitePeek)):
        if not allow_join:
            raise RuntimeError("源群未加入，且已设置 --no-join")
        h = invite_hash(source)
        upd = await client(ImportChatInviteRequest(h))
        chats = getattr(upd, "chats", None) or []
        if not chats:
            raise RuntimeError("导入邀请链接后未拿到群实体（可能需管理员审批）")
        log(f"已通过邀请链接加入源群: {entity_title(chats[0])}")
        return chats[0]
    if isinstance(ent, ChatInviteAlready):
        return ent.chat
    raise RuntimeError(f"源不是群/频道: {type(ent).__name__}")


# --------------------------------------------------------------------------- #
# 步骤 2：抓成员
# --------------------------------------------------------------------------- #
async def scrape_source(client, entity, source_label: str, out_csv: str, scrape_max: int) -> list:
    os.makedirs(os.path.dirname(os.path.abspath(out_csv)), exist_ok=True)
    seen = load_seen_ids(out_csv)
    new_file = not os.path.exists(out_csv) or os.path.getsize(out_csv) == 0
    rows = []
    with open(out_csv, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MEMBER_FIELDS)
        if new_file:
            w.writeheader()
        async for u in iter_participants_retry(client, entity, True):
            if not isinstance(u, User) or u.bot or u.id in seen:
                continue
            seen.add(u.id)
            row = {
                "src_group": source_label, "user_id": u.id,
                "access_hash": getattr(u, "access_hash", "") or "",
                "username": u.username or "",
                "first_name": (u.first_name or "").replace("\n", " "),
                "last_name": (u.last_name or "").replace("\n", " "),
                "phone": getattr(u, "phone", "") or "",
                "is_bot": 0, "is_premium": int(bool(getattr(u, "premium", False))),
                "status": type(getattr(u, "status", None)).__name__ if getattr(u, "status", None) else "",
                "last_seen": getattr(getattr(u, "status", None), "was_online", "") or "",
            }
            w.writerow(row)
            rows.append(row)
            if len(rows) % 100 == 0:
                f.flush()
                log(f"  抓取中... 本轮 {len(rows)} 条")
            if scrape_max and len(rows) >= scrape_max:
                break
    log(f"抓取完成: {len(rows)} 个新成员 -> {out_csv}")
    return rows


# --------------------------------------------------------------------------- #
# 步骤 3：目标群 + 权限
# --------------------------------------------------------------------------- #
async def prepare_target(client, target: str):
    ent = await resolve_peer(client, target)
    if not isinstance(ent, (Channel, Chat)):
        raise RuntimeError(f"目标不是群/频道: {type(ent).__name__}")
    kind = "channel" if isinstance(ent, Channel) else "chat"
    if kind == "channel":
        perms = await client.get_permissions(ent)
        is_admin = bool(getattr(perms, "is_admin", False) or getattr(perms, "is_creator", False))
        can_invite = bool(getattr(perms, "invite_users", False))
        if not (is_admin or can_invite):
            raise RuntimeError("当前账号不是目标群管理员 / 没有邀请成员权限（invite_users）")
    tgt_input = await client.get_input_entity(ent)
    return ent, kind, tgt_input


# --------------------------------------------------------------------------- #
# 步骤 4：邀请（带限速 / 每日上限 / 状态落盘）
# --------------------------------------------------------------------------- #
async def invite_candidates(client, session_name: str, tgt_input, target_kind: str,
                            cands: list, args) -> dict:
    done, today_ok = load_state(args.state)
    stats = {"ok": 0, "fail": 0, "skip": 0, "reasons": {}}

    def bump(reason):
        stats["reasons"][reason] = stats["reasons"].get(reason, 0) + 1

    for i, row in enumerate(cands, 1):
        if args.max_per_day > 0 and today_ok >= args.max_per_day:
            log(f"达到每日上限 {args.max_per_day}，停止（今日已成功 {today_ok}）")
            break
        uid = str(row.get("user_id", ""))
        uname = row.get("username", "")
        if not uid or uid in done:
            continue
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        base = {"ts": ts, "date": date.today().isoformat(), "user_id": uid, "username": uname, "session": session_name}

        if args.dry_run:
            stats["skip"] += 1
            bump("dry_run")
            log(f"[dry-run] {i}/{len(cands)} 将邀请 user_id={uid} @{uname}")
            continue

        try:
            res = await invite_user(client, tgt_input, target_kind, row)
            if res == "ok":
                stats["ok"] += 1
                today_ok += 1
                append_state(args.state, dict(base, status="ok", detail=""))
                log(f"[{i}/{len(cands)}] ok user_id={uid} @{uname}（今日 {today_ok}）")
            else:
                stats["skip"] += 1
                bump(res)
                append_state(args.state, dict(base, status=res, detail=""))
        except errors.FloodWaitError as e:
            wait = e.seconds + 5
            log(f"FloodWait {wait}s，等待后继续")
            append_state(args.state, dict(base, status="floodwait", detail=f"{e.seconds}s"))
            bump("floodwait")
            await asyncio.sleep(wait)
            continue  # 该用户未标记 ok，下次可重试
        except errors.PeerFloodError as e:
            log(f"PeerFlood：账号已被限流，停止本次邀请（该 session 需休息 1–3 天）: {e}")
            append_state(args.state, dict(base, status="peerflood", detail=str(e)[:200]))
            bump("peerflood")
            break
        except errors.UserPrivacyRestrictedError:
            stats["fail"] += 1; bump("privacy")
            append_state(args.state, dict(base, status="privacy", detail=""))
        except errors.UserNotMutualContactError:
            stats["fail"] += 1; bump("not_mutual")
            append_state(args.state, dict(base, status="not_mutual", detail=""))
        except errors.UserChannelsTooMuchError:
            stats["fail"] += 1; bump("too_much")
            append_state(args.state, dict(base, status="too_much", detail=""))
        except errors.UserKickedError:
            stats["fail"] += 1; bump("kicked")
            append_state(args.state, dict(base, status="kicked", detail=""))
        except (errors.UserDeactivatedError, errors.InputUserDeactivatedError):
            stats["fail"] += 1; bump("deactivated")
            append_state(args.state, dict(base, status="deactivated", detail=""))
        except errors.UserAlreadyParticipantError:
            stats["skip"] += 1; bump("already")
            append_state(args.state, dict(base, status="already", detail=""))
        except (errors.ChatAdminRequiredError, errors.ChatWriteForbiddenError) as e:
            log(f"无管理员权限，终止: {type(e).__name__}: {e}")
            append_state(args.state, dict(base, status="no_admin", detail=str(e)[:200]))
            bump("no_admin")
            break
        except Exception as e:
            stats["fail"] += 1; bump(type(e).__name__)
            append_state(args.state, dict(base, status="error", detail=f"{type(e).__name__}: {e}"[:200]))
            log(f"[{i}/{len(cands)}] error user_id={uid}: {type(e).__name__}: {e}")

        if args.min_delay > 0 or args.max_delay > 0:
            await asyncio.sleep(random.uniform(args.min_delay, max(args.min_delay, args.max_delay)))
    return stats


# --------------------------------------------------------------------------- #
# 执行一个任务
# --------------------------------------------------------------------------- #
async def run_task(client, session_name: str, task: dict, args) -> dict:
    src, tgt = task["source"], task["target"]
    limit = int(task.get("limit") or args.limit)
    dry_run = bool(task.get("dry_run")) or args.dry_run
    started = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log(f"===== 任务 {task.get('id')} | 源={src} → 目标={tgt} | limit={limit} | dry_run={dry_run} =====")

    src_ent = await ensure_source(client, src, allow_join=not args.no_join)
    log(f"源: {type(src_ent).__name__} {entity_title(src_ent)} id={getattr(src_ent, 'id', '?')}")

    tgt_ent, target_kind, tgt_input = await prepare_target(client, tgt)
    log(f"目标: {target_kind} {entity_title(tgt_ent)} id={tgt_ent.id}（权限校验通过）")

    members_csv = args.members or os.path.join(args.data_dir, f"members_{safe_name(src)}.csv")
    rows = await scrape_source(client, src_ent, src, members_csv, args.scrape_max)

    # 只邀请本次抓到的新成员（已成功的/机器人已在 scrape 过滤）
    done, _ = load_state(args.state)
    cands = [r for r in rows if str(r.get("user_id")) not in done]
    if limit > 0:
        cands = cands[:limit]
    log(f"候选 {len(cands)} 个（scrape_max={args.scrape_max}, limit={limit}）")

    stats = await invite_candidates(client, session_name, tgt_input, target_kind, cands, args)
    result = {
        "id": task.get("id"), "source": src, "target": tgt, "source_title": entity_title(src_ent),
        "target_title": entity_title(tgt_ent), "started": started,
        "finished": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "dry_run": dry_run, "scraped": len(rows), "candidates": len(cands),
        "ok": stats["ok"], "fail": stats["fail"], "skip": stats["skip"], "reasons": stats["reasons"],
        "members_csv": members_csv, "status": "done",
    }
    log(f"任务结束: ok={stats['ok']} fail={stats['fail']} skip={stats['skip']} reasons={stats['reasons']}")
    return result


def write_report(args, task, result) -> str:
    os.makedirs(args.report_dir, exist_ok=True)
    p = os.path.join(args.report_dir,
                     f"pull_{task.get('id') or 'manual'}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    return p


# --------------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------------- #
async def run_single(args, api_id, api_hash):
    client = await make_client(args.session, api_id, api_hash, args.phone)
    try:
        task = make_task(args.source, args.target, args.limit, args.dry_run, created_by="cli")
        res = await run_task(client, args.session, task, args)
        p = write_report(args, task, res)
        log(f"报告: {p}")
        return res
    finally:
        await client.disconnect()


def pick_pending(path: str) -> list:
    return [t for t in load_queue(path) if t.get("status", "pending") == "pending"]


async def run_queue(args, api_id, api_hash):
    """消费队列：每次处理前重读队列文件（bot 可能随时追加新任务）。
    --once 处理完当前 pending 里的第一个就退出；
    --watch 处理完所有 pending 后不退出，每隔 --interval 秒重读队列继续等新任务。"""
    client = await make_client(args.session, api_id, api_hash, args.phone)
    try:
        idle_logged = False
        while True:
            pending = pick_pending(args.queue)
            if not pending:
                if not args.watch or args.once:
                    if not idle_logged:
                        log("队列中没有 pending 任务")
                    return
                if not idle_logged:
                    log(f"队列为空，等待新任务（每 {args.interval:g}s 重读 {args.queue}）...")
                    idle_logged = True
                await asyncio.sleep(args.interval)
                continue
            idle_logged = False
            for t in pending:
                tid = t.get("id")
                update_task(args.queue, tid, {"status": "running",
                                              "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
                try:
                    res = await run_task(client, args.session, t, args)
                    res["status"] = "done"
                    update_task(args.queue, tid, {"status": "done"})
                except Exception as e:
                    log(f"任务 {tid} 失败: {type(e).__name__}: {e}")
                    err = f"{type(e).__name__}: {e}"[:300]
                    res = {"id": tid, "source": t.get("source"), "target": t.get("target"),
                           "status": "failed", "error": err}
                    update_task(args.queue, tid, {"status": "failed", "error": err})
                res["finished"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                update_task(args.queue, tid, {"finished_at": res["finished"]})
                append_result(args.results, res)
                if args.once:
                    return
    finally:
        await client.disconnect()


def main():
    ap = argparse.ArgumentParser(description="Telegram 源群抓成员 → 目标群邀请 工作流")
    ap.add_argument("--api-id", default=None)
    ap.add_argument("--api-hash", default=None)
    ap.add_argument("--session", default="tg_session")
    ap.add_argument("--phone", default=None)

    ap.add_argument("--source", help="源群：@username / t.me/xxx / t.me/+hash")
    ap.add_argument("--target", help="目标群：@username / t.me/xxx（当前账号需为管理员）")
    ap.add_argument("--limit", type=int, default=30, help="本次最多邀请多少个，默认 30")
    ap.add_argument("--scrape-max", type=int, default=500, help="本次最多抓多少个新成员作为候选，默认 500")
    ap.add_argument("--dry-run", action="store_true", help="只抓取 + 打印候选，不邀请")
    ap.add_argument("--no-join", action="store_true", help="不自动加入源群")

    ap.add_argument("--max-per-day", type=int, default=45, help="每日成功上限（按状态文件当天统计），默认 45")
    ap.add_argument("--min-delay", type=float, default=45.0)
    ap.add_argument("--max-delay", type=float, default=120.0)

    ap.add_argument("--state", default=os.path.join("logs", "invite_state.jsonl"))
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--members", default=None, help="成员 CSV 路径，默认 data/members_<源名>.csv")
    ap.add_argument("--report-dir", default=os.path.join("logs", "pull_reports"))

    ap.add_argument("--queue", default=None, help="队列文件，如 tasks/queue.jsonl")
    ap.add_argument("--results", default=os.path.join("tasks", "results.jsonl"))
    ap.add_argument("--once", action="store_true", help="队列模式：只处理一个任务")
    ap.add_argument("--watch", action="store_true", help="队列模式：常驻，空闲时每隔 --interval 秒重读队列")
    ap.add_argument("--interval", type=float, default=30.0, help="--watch 的轮询间隔秒数，默认 30")
    ap.add_argument("--list-queue", action="store_true", help="只列队列，不连 Telegram")
    args = ap.parse_args()

    if args.list_queue:
        q = load_queue(args.queue or os.path.join("tasks", "queue.jsonl"))
        print(f"队列共 {len(q)} 条，pending {sum(1 for t in q if t.get('status', 'pending') == 'pending')} 条")
        for t in q:
            print(f"  [{t.get('status', 'pending')}] {t.get('id')}  {t.get('source')} -> {t.get('target')}  limit={t.get('limit')}")
        return

    if args.queue:
        api_id, api_hash = load_api(args)
        asyncio.run(run_queue(args, api_id, api_hash))
        return

    if not args.source or not args.target:
        ap.error("需要 --source 和 --target，或使用 --queue")
    api_id, api_hash = load_api(args)
    asyncio.run(run_single(args, api_id, api_hash))


if __name__ == "__main__":
    main()
