#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tg_member_tool.py — Telegram 群成员采集 & 邀请入群工具（Telethon 1.4x + Python 3.9+）

子命令:
  resolve  查看群 / 频道 / 用户实体信息
  scrape   抓取一个或多个公开群/频道的成员 -> CSV（去重、断点续抓、FloodWait 自动等待、限速）
  merge    合并多个成员 CSV 并去重
  invite   把 CSV 中的成员邀请进目标群（限速、每日上限、状态落盘、幂等、多 session 轮换）
  stats    查看邀请状态文件统计

依赖: pip install telethon
凭据: 环境变量 TELEGRAM_API_ID / TELEGRAM_API_HASH（https://my.telegram.org/apps）
首次运行会提示输入手机号 + 验证码（Telethon 自动交互），登录后生成 <session>.session 文件。

示例:
  python scripts/tg_member_tool.py resolve @somegroup
  python scripts/tg_member_tool.py scrape @group1 @group2 --out data/scraped_members.csv
  python scripts/tg_member_tool.py scrape --from-csv data/tg_gamble_groups.csv --out data/scraped_members.csv --limit-groups 50
  python scripts/tg_member_tool.py merge data/a.csv data/b.csv -o data/all_members.csv
  python scripts/tg_member_tool.py invite --csv data/all_members.csv --target @mygroup --dry-run
  python scripts/tg_member_tool.py invite --csv data/all_members.csv --target @mygroup --max-per-day 40 --min-delay 45 --max-delay 120
  python scripts/tg_member_tool.py stats
"""
import argparse
import asyncio
import csv
import json
import os
import random
import sys
import time
from datetime import date, datetime

try:
    from telethon import TelegramClient, errors, types
    from telethon.tl.functions.channels import InviteToChannelRequest
    from telethon.tl.functions.messages import AddChatUserRequest, CheckChatInviteRequest, ImportChatInviteRequest
    from telethon.tl.types import Channel, Chat, ChatInviteAlready, InputUser, User
except ImportError:  # pragma: no cover
    sys.exit("缺少依赖: pip install telethon")

MEMBER_FIELDS = ["src_group", "user_id", "access_hash", "username", "first_name", "last_name",
                 "phone", "is_bot", "is_premium", "status", "last_seen"]
STATE_FIELDS = ["ts", "date", "user_id", "username", "session", "status", "detail"]
DEFAULT_STATE = os.path.join("logs", "invite_state.jsonl")


# --------------------------------------------------------------------------- #
# 通用工具
# --------------------------------------------------------------------------- #
def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def load_api(args):
    api_id = args.api_id or os.environ.get("TELEGRAM_API_ID")
    api_hash = args.api_hash or os.environ.get("TELEGRAM_API_HASH")
    if not api_id or not api_hash:
        sys.exit("缺少 API 凭据：请设置环境变量 TELEGRAM_API_ID / TELEGRAM_API_HASH（https://my.telegram.org/apps）")
    return int(api_id), str(api_hash)


async def make_client(session: str, api_id: int, api_hash: str, phone: str = None, quiet: bool = True):
    client = TelegramClient(session, api_id, api_hash,
                            device_model="tg-member-tool", system_version="Win10",
                            app_version="1.0", flood_sleep_threshold=60)
    await client.start(phone=lambda: phone if phone else os.environ.get("TELEGRAM_PHONE"))
    return client


def is_invite_link(s: str) -> bool:
    return "t.me/+" in s or "joinchat/" in s


def invite_hash(s: str) -> str:
    return s.split("t.me/")[-1].replace("joinchat/", "").lstrip("+").split("?")[0].strip()


async def resolve_peer(client, peer_str: str):
    """把 @name / t.me/xxx / t.me/+hash / 数字ID 解析成实体；未加入的邀请链接返回 ChatInvite 对象。"""
    s = peer_str.strip()
    if is_invite_link(s):
        h = invite_hash(s)
        inv = await client(CheckChatInviteRequest(h))
        if isinstance(inv, ChatInviteAlready):
            return inv.chat
        return inv  # ChatInvite / ChatInvitePeek（尚未加入）
    for prefix in ("https://t.me/", "http://t.me/", "t.me/", "@"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    s = s.split("?")[0].strip("/")
    if s.lstrip("-").isdigit():
        s = int(s)
    return await client.get_entity(s)


def entity_title(e) -> str:
    return getattr(e, "title", None) or getattr(e, "username", None) or getattr(e, "first_name", None) or str(getattr(e, "id", ""))


def read_csv_rows(path: str):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_seen_ids(csv_path: str):
    seen = set()
    if os.path.exists(csv_path):
        try:
            for r in read_csv_rows(csv_path):
                if r.get("user_id"):
                    seen.add(int(r["user_id"]))
        except Exception as e:
            log(f"读取已有 CSV 失败（忽略）: {e}")
    return seen


# --------------------------------------------------------------------------- #
# resolve
# --------------------------------------------------------------------------- #
async def cmd_resolve(args):
    api_id, api_hash = load_api(args)
    client = await make_client(args.session, api_id, api_hash, args.phone)
    try:
        for peer in args.peers:
            try:
                e = await resolve_peer(client, peer)
                kind = type(e).__name__
                extra = ""
                if isinstance(e, Channel):
                    extra = f" megagroup={e.megagroup} broadcast={e.broadcast} participants={getattr(e, 'participants_count', '?')}"
                elif isinstance(e, Chat):
                    extra = f" participants={getattr(e, 'participants_count', '?')}"
                log(f"{peer} -> {kind} id={getattr(e, 'id', '?')} title={entity_title(e)}{extra}")
            except Exception as ex:
                log(f"{peer} 解析失败: {type(ex).__name__}: {ex}")
    finally:
        await client.disconnect()


# --------------------------------------------------------------------------- #
# scrape
# --------------------------------------------------------------------------- #
async def iter_participants_retry(client, entity, aggressive: bool):
    """对 FloodWait 自动等待重试；对大群用 aggressive 分页。"""
    while True:
        try:
            async for u in client.iter_participants(entity, aggressive=aggressive):
                yield u
            return
        except errors.FloodWaitError as e:
            wait = e.seconds + 5
            log(f"FloodWait {wait}s，等待后重试...")
            await asyncio.sleep(wait)
        except (errors.ChatAdminRequiredError, errors.ChannelPrivateError,
                errors.ChatForbiddenError, errors.UserBannedInChannelError) as e:
            log(f"无权读取成员 ({type(e).__name__})，跳过该来源")
            return
        except errors.UsernameNotOccupiedError as e:
            log(f"用户名不存在，跳过: {e}")
            return


async def cmd_scrape(args):
    api_id, api_hash = load_api(args)
    out_path = args.out
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)

    targets = list(args.peers or [])
    if args.from_csv:
        rows = read_csv_rows(args.from_csv)
        for r in rows:
            v = (r.get("url") or r.get("username") or "").strip()
            if v:
                if not v.startswith("http") and not v.startswith("@"):
                    v = "https://t.me/" + v
                targets.append(v)
        if args.limit_groups > 0:
            targets = targets[: args.limit_groups]
    targets = list(dict.fromkeys(targets))
    if not targets:
        sys.exit("没有目标群：请传 @username / t.me 链接，或用 --from-csv")

    seen = load_seen_ids(out_path)
    new_file = not os.path.exists(out_path) or os.path.getsize(out_path) == 0
    f = open(out_path, "a", encoding="utf-8-sig", newline="")
    writer = csv.DictWriter(f, fieldnames=MEMBER_FIELDS)
    if new_file:
        writer.writeheader()
        f.flush()

    client = await make_client(args.session, api_id, api_hash, args.phone)
    total_new = 0
    try:
        for idx, tgt in enumerate(targets, 1):
            try:
                entity = await resolve_peer(client, tgt)
            except Exception as ex:
                log(f"[{idx}/{len(targets)}] {tgt} 解析失败: {type(ex).__name__}: {ex}")
                continue
            if not isinstance(entity, (Channel, Chat)):
                log(f"[{idx}/{len(targets)}] {tgt} 不是群/频道（{type(entity).__name__}），跳过")
                continue
            title = entity_title(entity)
            log(f"[{idx}/{len(targets)}] 开始抓取: {tgt} | {title}")
            n = 0
            try:
                async for u in iter_participants_retry(client, entity, args.aggressive):
                    if not isinstance(u, User) or u.id in seen:
                        continue
                    seen.add(u.id)
                    writer.writerow({
                        "src_group": tgt,
                        "user_id": u.id,
                        "access_hash": getattr(u, "access_hash", "") or "",
                        "username": u.username or "",
                        "first_name": (u.first_name or "").replace("\n", " "),
                        "last_name": (u.last_name or "").replace("\n", " "),
                        "phone": getattr(u, "phone", "") or "",
                        "is_bot": int(bool(u.bot)),
                        "is_premium": int(bool(getattr(u, "premium", False))),
                        "status": type(getattr(u, "status", None)).__name__ if getattr(u, "status", None) else "",
                        "last_seen": getattr(getattr(u, "status", None), "was_online", "") or "",
                    })
                    n += 1
                    total_new += 1
                    if n % args.flush == 0:
                        f.flush()
                        log(f"    ... {title} 已新增 {n} 条（累计 {total_new}）")
                    if args.delay and n % args.page == 0:
                        await asyncio.sleep(args.delay)
            except Exception as ex:
                log(f"    {title} 抓取中断: {type(ex).__name__}: {ex}")
            f.flush()
            log(f"[{idx}/{len(targets)}] 完成 {title}: 新增 {n} 条")
            if args.group_delay:
                await asyncio.sleep(args.group_delay)
    finally:
        f.close()
        await client.disconnect()
    log(f"全部完成：新增 {total_new} 条，文件 {out_path}（总去重 {len(seen)} 个 user_id）")


# --------------------------------------------------------------------------- #
# merge
# --------------------------------------------------------------------------- #
def cmd_merge(args):
    seen = set()
    rows = []
    for p in args.inputs:
        for r in read_csv_rows(p):
            uid = (r.get("user_id") or "").strip()
            if not uid or uid in seen:
                continue
            seen.add(uid)
            rows.append(r)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    fields = MEMBER_FIELDS
    with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    log(f"合并 {len(args.inputs)} 个文件 -> {args.out}: {len(rows)} 个唯一 user_id")


# --------------------------------------------------------------------------- #
# invite
# --------------------------------------------------------------------------- #
def load_state(path: str):
    done, today_ok = set(), 0
    today = date.today().isoformat()
    if not os.path.exists(path):
        return done, today_ok
    with open(path, "r", encoding="utf-8-sig") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("status") == "ok":
                done.add(str(rec.get("user_id")))
                if rec.get("date") == today:
                    today_ok += 1
    return done, today_ok


def append_state(path: str, rec: dict):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def pick_user_input(client, row):
    """返回 InputUser。优先用 access_hash（免额外请求），否则用 username 解析。"""
    uid = int(row["user_id"])
    ah = (row.get("access_hash") or "").strip()
    if ah:
        return InputUser(user_id=uid, access_hash=int(ah))
    return None


async def invite_user(client, target, target_kind: str, row) -> str:
    """对一个用户执行邀请，返回状态字符串。可能抛异常由调用方处理。"""
    inp = pick_user_input(client, row)
    if inp is None:
        uname = (row.get("username") or "").strip()
        if not uname:
            return "no_access_hash"
        ent = await client.get_entity(uname)
        inp = InputUser(user_id=ent.id, access_hash=ent.access_hash)
    if target_kind == "channel":
        await client(InviteToChannelRequest(target, [inp]))
    else:  # 普通群（非超级群）
        await client(AddChatUserRequest(user_id=inp.user_id, fwd_limit=10))
    return "ok"


async def cmd_invite(args):
    api_id, api_hash = load_api(args)
    rows = read_csv_rows(args.csv)
    if args.limit > 0:
        rows = rows[: args.limit]

    done, today_ok = load_state(args.state)
    max_per_day = args.max_per_day
    if max_per_day > 0 and today_ok >= max_per_day:
        log(f"今日已成功 {today_ok} 个，达到 --max-per-day {max_per_day}，退出")
        return

    sessions = [s.strip() for s in (args.sessions or args.session).split(",") if s.strip()]
    clients = []
    for sp in sessions:
        c = await make_client(sp, api_id, api_hash, args.phone)
        me = await c.get_me()
        clients.append({"name": sp, "client": c, "flooded": False})
        log(f"已登录 session {sp} (id={me.id})")
    if not clients:
        sys.exit("没有可用 session")

    target_entity = await resolve_peer(clients[0]["client"], args.target)
    if isinstance(target_entity, Channel):
        target_kind = "channel"
    elif isinstance(target_entity, Chat):
        target_kind = "chat"
    else:
        sys.exit("目标不是群/频道")
    tgt_input = await clients[0]["client"].get_input_entity(target_entity)
    log(f"目标: {entity_title(target_entity)} | 类型={target_kind} | id={target_entity.id} | dry_run={args.dry_run}")

    ok = fail = skip = 0
    si = 0  # 当前 session 轮询指针
    pending = [r for r in rows if str(r.get("user_id", "")) not in done and str(r.get("is_bot", "0")) not in ("1", "True", "true")]

    for i, row in enumerate(pending, 1):
        if max_per_day > 0 and today_ok >= max_per_day:
            log(f"达到今日上限 {max_per_day}，停止")
            break
        uid, uname = row.get("user_id", ""), row.get("username", "")
        if not uid:
            continue

        if args.dry_run:
            log(f"[dry-run] {i}/{len(pending)} 将邀请 user_id={uid} @{uname}")
            continue

        # 选一个未 flooded 的 session（轮询）
        active = [c for c in clients if not c["flooded"]]
        if not active:
            log("所有 session 均触发 PeerFlood，停止。稍后再试。")
            break
        slot = active[si % len(active)]
        si += 1
        client = slot["client"]

        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            res = await invite_user(client, tgt_input, target_kind, row)
            if res == "ok":
                ok += 1
                today_ok += 1
                append_state(args.state, {"ts": ts, "date": date.today().isoformat(), "user_id": uid,
                                          "username": uname, "session": slot["name"], "status": "ok", "detail": ""})
                log(f"[{i}/{len(pending)}] ok user_id={uid} @{uname} (session={slot['name']}, 今日 {today_ok})")
            else:
                skip += 1
                append_state(args.state, {"ts": ts, "date": date.today().isoformat(), "user_id": uid,
                                          "username": uname, "session": slot["name"], "status": res, "detail": ""})
                log(f"[{i}/{len(pending)}] skip({res}) user_id={uid}")
        except errors.FloodWaitError as e:
            wait = e.seconds + 5
            log(f"FloodWait {wait}s，等待...")
            append_state(args.state, {"ts": ts, "date": date.today().isoformat(), "user_id": uid,
                                      "username": uname, "session": slot["name"], "status": "floodwait",
                                      "detail": f"{e.seconds}s"})
            await asyncio.sleep(wait)
            continue  # 该用户下轮重试（不在 done 里）
        except errors.PeerFloodError as e:
            slot["flooded"] = True
            log(f"PeerFlood（账号被限流）session={slot['name']} 标记停用: {e}")
            append_state(args.state, {"ts": ts, "date": date.today().isoformat(), "user_id": uid,
                                      "username": uname, "session": slot["name"], "status": "peerflood",
                                      "detail": str(e)})
            continue
        except errors.UserPrivacyRestrictedError:
            fail += 1
            append_state(args.state, {"ts": ts, "date": date.today().isoformat(), "user_id": uid,
                                      "username": uname, "session": slot["name"], "status": "privacy", "detail": ""})
        except errors.UserNotMutualContactError:
            fail += 1
            append_state(args.state, {"ts": ts, "date": date.today().isoformat(), "user_id": uid,
                                      "username": uname, "session": slot["name"], "status": "not_mutual", "detail": ""})
        except errors.UserChannelsTooMuchError:
            fail += 1
            append_state(args.state, {"ts": ts, "date": date.today().isoformat(), "user_id": uid,
                                      "username": uname, "session": slot["name"], "status": "too_much", "detail": ""})
        except errors.UserKickedError:
            fail += 1
            append_state(args.state, {"ts": ts, "date": date.today().isoformat(), "user_id": uid,
                                      "username": uname, "session": slot["name"], "status": "kicked", "detail": ""})
        except (errors.UserDeactivatedError, errors.InputUserDeactivatedError):
            fail += 1
            append_state(args.state, {"ts": ts, "date": date.today().isoformat(), "user_id": uid,
                                      "username": uname, "session": slot["name"], "status": "deactivated", "detail": ""})
        except errors.UserAlreadyParticipantError:
            skip += 1
            append_state(args.state, {"ts": ts, "date": date.today().isoformat(), "user_id": uid,
                                      "username": uname, "session": slot["name"], "status": "already", "detail": ""})
        except (errors.ChatAdminRequiredError, errors.ChatWriteForbiddenError) as e:
            log(f"没有管理权限，终止: {type(e).__name__}: {e}")
            append_state(args.state, {"ts": ts, "date": date.today().isoformat(), "user_id": uid,
                                      "username": uname, "session": slot["name"], "status": "no_admin", "detail": str(e)})
            break
        except Exception as e:
            fail += 1
            append_state(args.state, {"ts": ts, "date": date.today().isoformat(), "user_id": uid,
                                      "username": uname, "session": slot["name"], "status": "error",
                                      "detail": f"{type(e).__name__}: {e}"[:300]})
            log(f"[{i}/{len(pending)}] error user_id={uid}: {type(e).__name__}: {e}")

        # 限速：每个用户之后随机停顿
        if args.min_delay > 0 or args.max_delay > 0:
            d = random.uniform(args.min_delay, max(args.min_delay, args.max_delay))
            await asyncio.sleep(d)

    for c in clients:
        await c["client"].disconnect()
    log(f"invite 结束: ok={ok} fail={fail} skip={skip} 今日成功={today_ok} 状态文件={args.state}")


# --------------------------------------------------------------------------- #
# stats
# --------------------------------------------------------------------------- #
def cmd_stats(args):
    p = args.state
    if not os.path.exists(p):
        print(f"状态文件不存在: {p}")
        return
    cnt, by_day, by_status = {}, {}, {}
    total = 0
    for line in open(p, "r", encoding="utf-8-sig"):
        try:
            rec = json.loads(line)
        except Exception:
            continue
        total += 1
        st = rec.get("status", "?")
        by_status[st] = by_status.get(st, 0) + 1
        d = rec.get("date", "?")
        by_day[d] = by_day.get(d, 0) + (1 if st == "ok" else 0)
    print(f"状态文件: {p}  总记录: {total}")
    print("按状态:", json.dumps(by_status, ensure_ascii=False))
    print("按日期(ok):", json.dumps(by_day, ensure_ascii=False, sort_keys=True))


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def build_parser():
    p = argparse.ArgumentParser(description="Telegram 群成员采集 & 邀请入群工具 (Telethon)")
    p.add_argument("--api-id", default=None, help="默认读环境变量 TELEGRAM_API_ID")
    p.add_argument("--api-hash", default=None, help="默认读环境变量 TELEGRAM_API_HASH")
    p.add_argument("--session", default="tg_session", help="session 名/路径，默认 tg_session")
    p.add_argument("--phone", default=None, help="手机号（仅首次登录需要，也可用环境变量 TELEGRAM_PHONE）")
    sub = p.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("resolve", help="查看实体信息")
    pr.add_argument("peers", nargs="+")

    ps = sub.add_parser("scrape", help="抓群成员导出 CSV")
    ps.add_argument("peers", nargs="*", help="@username / t.me/xxx / t.me/+hash / 数字ID")
    ps.add_argument("--from-csv", default=None, help="从 CSV 的 url/username 列批量取目标（如 data/tg_gamble_groups.csv）")
    ps.add_argument("--limit-groups", type=int, default=0, help="从 --from-csv 最多取多少个群")
    ps.add_argument("--out", default=os.path.join("data", "scraped_members.csv"))
    ps.add_argument("--aggressive", action="store_true", default=True, help="大群全量分页（默认开）")
    ps.add_argument("--delay", type=float, default=2.0, help="每 --page 条后停顿秒数，默认 2")
    ps.add_argument("--page", type=int, default=200, help="每多少条停顿一次，默认 200")
    ps.add_argument("--group-delay", type=float, default=3.0, help="每个群抓完后停顿秒数，默认 3")
    ps.add_argument("--flush", type=int, default=100, help="每多少条落盘一次，默认 100")

    pm = sub.add_parser("merge", help="合并多个成员 CSV 去重")
    pm.add_argument("inputs", nargs="+")
    pm.add_argument("-o", "--out", default=os.path.join("data", "all_members.csv"))

    pi = sub.add_parser("invite", help="把 CSV 成员邀请进目标群")
    pi.add_argument("--csv", default=os.path.join("data", "scraped_members.csv"))
    pi.add_argument("--target", required=True, help="@username / t.me 链接 / 数字ID")
    pi.add_argument("--state", default=DEFAULT_STATE)
    pi.add_argument("--sessions", default=None, help="逗号分隔多个 session，轮询使用，如 a,b")
    pi.add_argument("--dry-run", action="store_true")
    pi.add_argument("--limit", type=int, default=0, help="本次最多处理条数，0=不限")
    pi.add_argument("--max-per-day", type=int, default=45, help="每日成功上限（状态文件按日期统计），默认 45")
    pi.add_argument("--min-delay", type=float, default=45.0)
    pi.add_argument("--max-delay", type=float, default=120.0)

    pst = sub.add_parser("stats", help="查看邀请状态统计")
    pst.add_argument("--state", default=DEFAULT_STATE)
    return p


def main():
    args = build_parser().parse_args()
    if args.cmd == "resolve":
        asyncio.run(cmd_resolve(args))
    elif args.cmd == "scrape":
        asyncio.run(cmd_scrape(args))
    elif args.cmd == "merge":
        cmd_merge(args)
    elif args.cmd == "invite":
        asyncio.run(cmd_invite(args))
    elif args.cmd == "stats":
        cmd_stats(args)


if __name__ == "__main__":
    main()
