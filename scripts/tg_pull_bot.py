#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tg_pull_bot.py — Telegram Bot 控制端（只负责「收命令 → 写队列」和「读结果 → 回消息」）

为什么 Bot 不能直接拉人：
  Telegram 官方 Bot API 没有「读取群成员列表」和「把用户拉进群」的能力
  （getChatMember 只能查单个、createChatInviteLink 只能生成链接）。抓成员/邀请成员
  必须由 userbot（个人账号 Telethon，见 scripts/tg_pull_workflow.py）来执行。
  所以这里的架构是：Bot = 控制面（入队），userbot = 执行面（消费队列）。

用法:
  set TG_BOT_TOKEN=123456789:ABCdef...        # @BotFather 拿到的 token
  set TG_BOT_ADMIN_IDS=123456789,987654321     # 允许操作的 TG 数字 user id（@userinfobot 查）
  python scripts/tg_pull_bot.py
  python scripts/tg_pull_bot.py --token 123:ABC --admins 111,222 --queue tasks/queue.jsonl --results tasks/results.jsonl
  python scripts/tg_pull_bot.py --once         # 只拉一轮 getUpdates 就退出（调试）
  python scripts/tg_pull_bot.py --selftest     # 离线自测命令解析/入队/取消，不连网

同时另开一个终端跑执行端（userbot）:
  python scripts/tg_pull_workflow.py --queue tasks/queue.jsonl --watch --interval 30

Bot 命令（仅白名单管理员可用）:
  /pull <源群> <目标群> [limit=30] [dryrun]   入队一条「抓源群成员 → 邀请进目标群」任务
  /queue                                      看队列
  /status                                     队列统计 + 最近结果
  /results [n]                                最近 n 条执行结果（默认 5）
  /cancel <task_id>                           取消 pending/running 任务
  /help                                       帮助

依赖: pip install requests（仅 poll_loop / tg_api 用到；--selftest 不需要）
"""
import argparse
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def new_task_id() -> str:
    # 与 tg_pull_workflow.make_task 的 id 格式保持一致：YYYYmmddHHMMSS-6位hex
    return datetime.now().strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]


def read_jsonl(path: str) -> list:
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


def append_jsonl(path: str, rec: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def write_jsonl_atomic(path: str, rows: list) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def load_offset(path: str) -> int:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return int(f.read().strip() or 0)
    except Exception:
        return 0


def save_offset(path: str, offset: int) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(str(offset))


# --------------------------------------------------------------------------- #
# 群标识规范化
# --------------------------------------------------------------------------- #
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")
_HASH_RE = re.compile(r"^[A-Za-z0-9_-]{10,128}$")
_PREFIXES = ("https://t.me/", "http://t.me/", "https://telegram.me/", "http://telegram.me/",
             "t.me/", "telegram.me/")


def normalize_source(s: str):
    """源群：@username / username / t.me/xxx / t.me/+hash / t.me/joinchat/xxx → (规范值, 错误信息)"""
    t = (s or "").strip()
    if not t:
        return None, "源群不能为空"
    for p in _PREFIXES:
        if t.lower().startswith(p):
            t = t[len(p):]
            break
    if t.startswith("joinchat/"):
        t = "+" + t[len("joinchat/"):]
    if t.startswith("+"):
        h = t[1:].split("?")[0].strip("/")
        if not _HASH_RE.match(h):
            return None, "邀请链接 hash 不合法（应为 t.me/+xxxxxxxx）"
        return "t.me/+" + h, None
    t = t.lstrip("@").split("?")[0].strip("/")
    if _NAME_RE.match(t):
        return "@" + t, None
    return None, "源群需为 @username、t.me/username 或 t.me/+hash 形式"


def normalize_target(s: str):
    """目标群：只接受公开 @username（执行端要拿它校验管理员权限）；不接受邀请链接。"""
    t = (s or "").strip()
    if not t:
        return None, "目标群不能为空"
    for p in _PREFIXES:
        if t.lower().startswith(p):
            t = t[len(p):]
            break
    if t.startswith("+") or t.startswith("joinchat/"):
        return None, "目标群必须是公开 @username（执行端需校验管理员权限），不能是邀请链接"
    t = t.lstrip("@").split("?")[0].strip("/")
    if _NAME_RE.match(t):
        return "@" + t, None
    return None, "目标群需为 @username 或 t.me/username 形式"


# --------------------------------------------------------------------------- #
# 命令处理（纯逻辑，不碰网络 → 可离线单测）
# --------------------------------------------------------------------------- #
HELP_TEXT = """可用命令（仅管理员白名单）：
/pull <源群> <目标群> [limit=30] [dryrun]
    入队一条任务：抓「源群」成员 → 逐个邀请进「目标群」
    源群写法：@username / t.me/username / t.me/+hash（私密群邀请链接）
    目标群写法：@username（必须是 bot 对应 userbot 账号为管理员的群）
    limit：本次最多邀请人数 1-200，默认 30；加 dryrun 只抓不邀
    例：/pull @source_group @my_target 20
        /pull t.me/+AbCdEfGhIjK @my_target 10 dryrun
/queue              看队列
/status             队列统计 + 最近执行结果
/results [n]        最近 n 条结果（默认 5）
/cancel <task_id>   取消某个 pending/running 任务
/help               本帮助

说明：本 bot 只是控制端，真正抓成员/邀请由 tg_pull_workflow.py（userbot 账号）执行。
     执行端需在运行：python scripts/tg_pull_workflow.py --queue tasks/queue.jsonl --watch
"""


def _fmt_task_line(t: dict) -> str:
    return (f"[{t.get('status', 'pending')}] {t.get('id')}  {t.get('source')} -> {t.get('target')}  "
            f"limit={t.get('limit')}  dry={bool(t.get('dry_run'))}")


def _fmt_result_line(r: dict) -> str:
    if r.get("status") == "failed":
        return (f"✗ {r.get('id')} failed  {r.get('source')} -> {r.get('target')}  "
                f"error={str(r.get('error', ''))[:160]}  @{r.get('finished', '')}")
    reasons = r.get("reasons") or {}
    rs = ("  reasons=" + ",".join(f"{k}:{v}" for k, v in reasons.items())) if reasons else ""
    return (f"✓ {r.get('id')} {r.get('status')}  ok={r.get('ok', 0)} fail={r.get('fail', 0)} "
            f"skip={r.get('skip', 0)} scraped={r.get('scraped', 0)} cand={r.get('candidates', 0)}  "
            f"{r.get('source')} -> {r.get('target')}{rs}  @{r.get('finished', '')}")


def handle_command(text: str, user_id: int, admins: set, queue_path: str, results_path: str) -> str:
    """处理一条 /命令 文本，返回回复文本；返回空字符串表示不回复。"""
    text = (text or "").strip()
    if not text.startswith("/"):
        return ""
    if admins and int(user_id) not in admins:
        return "无权使用本 bot。你的 user id: %s（把该数字加入 TG_BOT_ADMIN_IDS 白名单后生效）" % user_id
    if not admins:
        return "未配置管理员白名单（TG_BOT_ADMIN_IDS），拒绝所有命令。你的 user id: %s" % user_id

    tokens = text.split()
    cmd = tokens[0].split("@", 1)[0].lower()
    args = tokens[1:]

    if cmd in ("/help", "/start"):
        return HELP_TEXT

    if cmd == "/pull":
        if len(args) < 2:
            return "用法: /pull <源群> <目标群> [limit=30] [dryrun]\n例: /pull @source_group @my_target 20"
        src_raw, tgt_raw = args[0], args[1]
        limit, dry_run = 30, False
        for a in args[2:]:
            if a.lower() in ("dryrun", "dry", "dry-run", "--dry-run"):
                dry_run = True
                continue
            try:
                limit = int(a)
            except ValueError:
                return f"无法解析参数: {a}（limit 需为 1-200 的整数，或 dryrun）"
            if not (1 <= limit <= 200):
                return "limit 需为 1-200 的整数"
        src, err = normalize_source(src_raw)
        if err:
            return "源群无效: " + err
        tgt, err = normalize_target(tgt_raw)
        if err:
            return "目标群无效: " + err
        if src.lower() == tgt.lower():
            return "源群与目标群相同，任务无意义，未入队"

        tasks = read_jsonl(queue_path)
        for t in tasks:
            if (t.get("status", "pending") == "pending"
                    and str(t.get("source", "")).lower() == src.lower()
                    and str(t.get("target", "")).lower() == tgt.lower()):
                return f"已有相同 pending 任务 {t.get('id')}，不重复入队。/cancel {t.get('id')} 可取消。"

        task = {
            "id": new_task_id(), "source": src, "target": tgt, "limit": limit, "dry_run": dry_run,
            "status": "pending", "created_by": f"bot:{user_id}", "created_at": now_str(), "error": "",
        }
        append_jsonl(queue_path, task)
        return (f"已入队: {task['id']}\n  源: {src}\n  目标: {tgt}\n  limit={limit}  dry_run={dry_run}\n"
                f"等待执行端（tg_pull_workflow.py --queue --watch）消费；/status 看进度。")

    if cmd == "/queue":
        tasks = read_jsonl(queue_path)
        if not tasks:
            return "队列为空"
        pend = sum(1 for t in tasks if t.get("status", "pending") == "pending")
        lines = [f"队列共 {len(tasks)} 条，pending {pend} 条"]
        show = tasks[-20:]
        if len(tasks) > 20:
            lines.append(f"（仅显示最近 20 条，共 {len(tasks)} 条）")
        lines += [_fmt_task_line(t) for t in show]
        return "\n".join(lines)

    if cmd == "/status":
        tasks = read_jsonl(queue_path)
        res = read_jsonl(results_path)
        cnt = {}
        for t in tasks:
            k = t.get("status", "pending")
            cnt[k] = cnt.get(k, 0) + 1
        lines = [
            "队列: 总 {tot} | pending {pending} | running {running} | done {done} | failed {failed} | cancelled {cancelled}".format(
                tot=len(tasks), pending=cnt.get("pending", 0), running=cnt.get("running", 0),
                done=cnt.get("done", 0), failed=cnt.get("failed", 0), cancelled=cnt.get("cancelled", 0)),
        ]
        if res:
            lines.append(f"执行结果共 {len(res)} 条，最近一条：")
            lines.append(_fmt_result_line(res[-1]))
        else:
            lines.append("暂无执行结果")
        if cnt.get("pending", 0) or cnt.get("running", 0):
            lines.append("提示：若长期停在 pending，请确认执行端 tg_pull_workflow.py --queue tasks/queue.jsonl --watch 正在运行。")
        return "\n".join(lines)

    if cmd == "/results":
        n = 5
        if args:
            try:
                n = max(1, min(20, int(args[0])))
            except ValueError:
                return "用法: /results [n]（n 为 1-20 的整数）"
        res = read_jsonl(results_path)
        if not res:
            return "暂无执行结果"
        res = res[-n:]
        return f"最近 {len(res)} 条结果：\n" + "\n".join(_fmt_result_line(r) for r in res)

    if cmd == "/cancel":
        if not args:
            return "用法: /cancel <task_id>（/queue 查看 id）"
        tid = args[0]
        tasks = read_jsonl(queue_path)
        hit = None
        for t in tasks:
            if t.get("id") == tid:
                hit = t
                break
        if hit is None:
            return f"未找到任务 {tid}（/queue 查看 id）"
        old = hit.get("status", "pending")
        if old not in ("pending", "running"):
            return f"任务 {tid} 当前状态 {old}，无法取消"
        hit["status"] = "cancelled"
        hit["finished_at"] = now_str()
        hit["error"] = hit.get("error") or "cancelled by bot"
        write_jsonl_atomic(queue_path, tasks)
        msg = f"已取消任务 {tid}"
        if old == "running":
            msg += "（执行端可能正在跑该任务：已发出的邀请不可撤回，执行端跑完会以 done/failed 覆盖状态）"
        return msg

    return f"未知命令 {tokens[0]}，/help 查看可用命令"


# --------------------------------------------------------------------------- #
# Telegram Bot API（长轮询）
# --------------------------------------------------------------------------- #
def tg_api(token: str, method: str, http_timeout: float = 60.0, **params):
    import requests  # 延迟导入：--selftest 不需要 requests

    url = f"https://api.telegram.org/bot{token}/{method}"
    r = requests.post(url, json=params, timeout=http_timeout)
    try:
        data = r.json()
    except Exception:
        raise RuntimeError(f"{method}: HTTP {r.status_code} 非 JSON 响应: {r.text[:200]}")
    if not data.get("ok"):
        raise RuntimeError(f"{method}: HTTP {data.get('error_code')} {data.get('description')}")
    return data


def poll_loop(token: str, admins: set, queue_path: str, results_path: str,
              offset_path: str, poll_timeout: int = 25, once: bool = False) -> None:
    offset = load_offset(offset_path)
    log(f"开始长轮询 getUpdates（offset={offset}, timeout={poll_timeout}s）")
    while True:
        try:
            data = tg_api(token, "getUpdates", http_timeout=poll_timeout + 15,
                          offset=offset, timeout=poll_timeout, allowed_updates=["message"])
        except Exception as e:
            msg = str(e)
            if "401" in msg or "Unauthorized" in msg:
                sys.exit(f"bot token 无效: {msg}")
            if "409" in msg or "Conflict" in msg:
                sys.exit(f"getUpdates 冲突（另一个进程或 webhook 占用了该 bot）: {msg}")
            log(f"getUpdates 失败: {msg}；5 秒后重试")
            time.sleep(5)
            continue

        for upd in data.get("result", []):
            offset = int(upd["update_id"]) + 1
            save_offset(offset_path, offset)
            m = upd.get("message") or {}
            text = (m.get("text") or "").strip()
            chat_id = (m.get("chat") or {}).get("id")
            uid = (m.get("from") or {}).get("id")
            if not text.startswith("/") or chat_id is None or uid is None:
                continue
            log(f"收到命令: from={uid} chat={chat_id} text={text[:120]}")
            try:
                reply = handle_command(text, uid, admins, queue_path, results_path)
            except Exception as e:  # 单条命令异常不影响轮询
                reply = f"处理命令出错: {type(e).__name__}: {e}"
            if not reply:
                continue
            try:
                tg_api(token, "sendMessage", chat_id=chat_id, text=reply[:3900])
            except Exception as e:
                log(f"sendMessage 失败: {e}")

        if once:
            return


# --------------------------------------------------------------------------- #
# 离线自测（不连网）
# --------------------------------------------------------------------------- #
def selftest() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        q = os.path.join(td, "tasks", "queue.jsonl")
        r = os.path.join(td, "tasks", "results.jsonl")
        admins = {1001}
        ok = lambda t, uid=1001: handle_command(t, uid, admins, q, r)  # noqa: E731

        # 1) 非白名单拒绝；空白名单拒绝
        assert "无权" in handle_command("/queue", 2002, admins, q, r)
        assert "白名单" in handle_command("/queue", 1001, set(), q, r)
        # 2) help
        assert "/pull" in ok("/help") and "/cancel" in ok("/start")
        # 3) 空队列
        assert "为空" in ok("/queue")
        assert "暂无" in ok("/status")
        assert "暂无" in ok("/results")
        # 4) 正常入队
        rep = ok("/pull @source_group @my_target 10 dryrun")
        assert "已入队" in rep, rep
        tasks = read_jsonl(q)
        assert len(tasks) == 1
        t0 = tasks[0]
        assert t0["source"] == "@source_group" and t0["target"] == "@my_target"
        assert t0["limit"] == 10 and t0["dry_run"] is True and t0["status"] == "pending"
        assert t0["created_by"] == "bot:1001" and len(t0["id"]) == 21
        # 5) 重复 pending 被拒
        assert "不重复入队" in ok("/pull @source_group @my_target")
        assert len(read_jsonl(q)) == 1
        # 6) 参数校验
        assert "相同" in ok("/pull @source_group @source_group")
        assert "无法解析" in ok("/pull @source_group @my_target abc")
        assert "limit" in ok("/pull @source_group @my_target 999")
        assert "无法解析" in ok("/pull @source_group @my_target 10 xyz")
        assert "目标群无效" in ok("/pull @source_group t.me/+AbCdEfGhIjK")
        assert "源群无效" in ok("/pull @@@ @my_target")
        # 7) 邀请链接作为源 + 带 @botname 后缀的命令
        rep = ok("/pull@my_bot t.me/+AbCdEfGhIjK @my_target 5 loud")
        assert "无法解析" in rep  # loud 不是合法参数
        rep = ok("/pull@my_bot t.me/joinchat/AbCdEfGhIjK @my_target 5")
        assert "已入队" in rep, rep
        tasks = read_jsonl(q)
        assert tasks[-1]["source"] == "t.me/+AbCdEfGhIjK" and tasks[-1]["limit"] == 5
        # 8) queue / status 文本
        rep = ok("/queue")
        assert "队列共 2 条" in rep and "@source_group -> @my_target" in rep and "pending 2" in rep
        assert "队列: 总 2" in ok("/status")
        # 9) cancel
        tid = tasks[0]["id"]
        assert "已取消" in ok(f"/cancel {tid}")
        assert read_jsonl(q)[0]["status"] == "cancelled"
        assert "无法取消" in ok(f"/cancel {tid}")
        assert "未找到" in ok("/cancel no-such-id")
        assert "pending 1" in ok("/queue")
        # 10) results 回显
        append_jsonl(r, {"id": tid, "source": "@a_b", "target": "@b_c",
                         "status": "failed", "error": "PeerFloodError: x"})
        append_jsonl(r, {"id": tasks[1]["id"], "source": "@source_group", "target": "@my_target",
                         "status": "done", "ok": 4, "fail": 1, "skip": 2, "scraped": 20, "candidates": 7,
                         "reasons": {"privacy": 1}, "finished": "2026-12-28 10:00:00"})
        rep = ok("/results")
        assert "failed" in rep and "ok=4" in rep and "privacy:1" in rep, rep
        assert "最近 1 条" in ok("/results 1")
        assert "队列: 总 2" in ok("/status") and "ok=4" in ok("/status")
        # 11) 其他
        assert "未知命令" in ok("/nope")
        assert handle_command("hello", 1001, admins, q, r) == ""
        # 12) 坏行跳过
        with open(q, "a", encoding="utf-8") as f:
            f.write("bad-json\n")
        assert len(read_jsonl(q)) == 2


def main():
    ap = argparse.ArgumentParser(description="Telegram Bot 控制端：把「源群 → 目标群」拉人任务入队，由 userbot 执行")
    ap.add_argument("--token", default=os.environ.get("TG_BOT_TOKEN") or os.environ.get("BOT_TOKEN"),
                    help="BotFather token，默认读环境变量 TG_BOT_TOKEN / BOT_TOKEN")
    ap.add_argument("--admins", default=os.environ.get("TG_BOT_ADMIN_IDS") or os.environ.get("BOT_ADMIN_IDS") or "",
                    help="允许操作的 TG 数字 user id，逗号分隔；默认读环境变量 TG_BOT_ADMIN_IDS")
    ap.add_argument("--queue", default=os.path.join("tasks", "queue.jsonl"))
    ap.add_argument("--results", default=os.path.join("tasks", "results.jsonl"))
    ap.add_argument("--offset", default=os.path.join("tasks", "bot_offset.txt"))
    ap.add_argument("--poll-timeout", type=int, default=25, help="getUpdates 长轮询秒数，默认 25")
    ap.add_argument("--once", action="store_true", help="只拉一轮 updates 就退出（调试）")
    ap.add_argument("--selftest", action="store_true", help="离线自测命令解析/入队/取消，不连网")
    args = ap.parse_args()

    if args.selftest:
        selftest()
        print("SELFTEST_OK")
        return

    if not args.token:
        sys.exit("缺少 bot token：设置环境变量 TG_BOT_TOKEN，或传 --token（@BotFather 获取）")
    admins = {int(x) for x in re.split(r"[,\s]+", args.admins.strip()) if x}
    if not admins:
        sys.exit("缺少管理员白名单：设置 TG_BOT_ADMIN_IDS=123456789（多个逗号分隔，可向 @userinfobot 查自己的 id）")
    log(f"bot 控制端启动 | 管理员 {sorted(admins)} | 队列 {args.queue} | 结果 {args.results}")
    poll_loop(args.token, admins, args.queue, args.results, args.offset,
              poll_timeout=args.poll_timeout, once=args.once)


if __name__ == "__main__":
    main()
