# -*- coding: utf-8 -*-
"""按「分节标题」抽取博彩/棋牌/彩票相关 Telegram 链接（适用于导航站 README 结构）"""
import os, re, csv, sys, io, collections

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(HERE, "repos")
OUT = os.path.join(HERE, "extract")
os.makedirs(OUT, exist_ok=True)

SEC_KW = re.compile(r'^(?:#+\s*)?(?:.*?)(博彩|棋牌|彩票|菠菜|娱乐城|赌场|六合彩|体育|电竞|真人|快三|足球|投注|外围|网赚|BC|CP|QP|博彩群组|博彩群|棋牌群|彩票群)', re.I)
URL = re.compile(r'(?:https?://)?t\.me/(?:joinchat/|\+)?([A-Za-z0-9_]{4,64})')
SKIP_SECTION = re.compile(r'^(?:#+\s*)?(?:.*?)(教程|入门|机器人|bot|BOT|说明|目录|贡献|免责|许可|License|安装|部署|如何)')

def walk_md(base):
    for dp, dn, fn in os.walk(base):
        dn[:] = [d for d in dn if d not in (".git", "node_modules")]
        for f in fn:
            if f.lower().endswith((".md", ".txt")):
                yield os.path.join(dp, f)

found = collections.OrderedDict()   # username -> (section, line)
for repo in sorted(os.listdir(BASE)):
    rdir = os.path.join(BASE, repo)
    if not os.path.isdir(rdir):
        continue
    for p in walk_md(rdir):
        try:
            if os.path.getsize(p) > 6 * 1024 * 1024:
                continue
            txt = open(p, encoding="utf-8", errors="ignore").read()
        except Exception:
            continue
        cur = None
        for line in txt.splitlines():
            s = line.strip()
            if not s:
                continue
            # 新分节标题：短行 + 关键字 + 无 http
            if len(s) < 60 and "http" not in s and "t.me" not in s and not s.startswith("|") \
               and not s.startswith("-") and not re.match(r'^\d+[\.、)]', s) \
               and SEC_KW.search(s) and not SKIP_SECTION.search(s):
                cur = re.sub(r'^[#>\*\-\s]+', '', s)[:40]
                continue
            if len(s) < 70 and ("http" not in s) and s.startswith("##"):
                cur = None
                continue
            if cur and ("t.me/" in line):
                for m in URL.finditer(line):
                    u = m.group(1)
                    if u.lower() in ("joinchat", "share", "s"):
                        continue
                    if u not in found:
                        found[u] = (cur, line.strip()[:220], f"{repo}:{os.path.relpath(p, rdir).replace(chr(92), '/')}")
print("section-tagged tg links:", len(found))

rows = []
for u, (sec, line, src) in found.items():
    rows.append({"username": u, "url": f"https://t.me/{u}", "section": sec, "context": line, "source": src})
with open(os.path.join(OUT, "tg_links_gamble_sections.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["username", "url", "section", "context", "source"])
    w.writeheader()
    w.writerows(rows)

cnt = collections.Counter(r["section"] for r in rows)
print("sections:")
for s, c in cnt.most_common(40):
    print(f"  {c:4d}  {s}")

# 与已有 strong 列表对比
prev = set()
for fn in ("tg_links_gamble_strong.csv", "tg_links_gamble_weak.csv"):
    p = os.path.join(OUT, fn)
    if os.path.exists(p):
        for r in csv.DictReader(open(p, encoding="utf-8-sig")):
            prev.add(r["username"])
new = [r for r in rows if r["username"] not in prev]
print("new (not in ctx-match list):", len(new))
for r in new[:40]:
    print(" ", r["username"], "|", r["section"], "|", r["context"][:120])
