# -*- coding: utf-8 -*-
"""遍历克隆仓库，抽取 t.me 链接 + 域名 + 上下文，按博彩关键词分类"""
import os, re, json, csv, sys, io, collections

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "repos")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extract")
os.makedirs(OUT, exist_ok=True)

TEXT_EXT = {".md", ".txt", ".json", ".jsonl", ".csv", ".html", ".htm", ".js", ".yml", ".yaml", ".tsv", ".xml"}
SKIP_DIR = {".git", "node_modules", "dist", "build", "images", "img", "assets", "static", "vendor"}
MAX_SIZE = 8 * 1024 * 1024

TG_RE = re.compile(r'(?:https?://)?t\.me/(?:joinchat/|\+)?([A-Za-z0-9_]{4,64})')
TG_JOIN_RE = re.compile(r'(?:https?://)?t\.me/(?:\+|joinchat)/([A-Za-z0-9_\-]{8,64})')
URL_RE = re.compile(r'https?://([A-Za-z0-9\-\.]+\.[A-Za-z]{2,})')
DOMAIN_BARE = re.compile(r'(?<![\w@./-])((?:[a-zA-Z0-9-]{1,63}\.)+(?:com|net|org|vip|cc|tv|io|me|top|xyz|app|club|bet|win|site|online|info|pro|asia|www|co|la|live|games|casino|link))(?![a-zA-Z0-9-])')

GAMBLE_KW = ["博彩", "棋牌", "菠菜", "娱乐城", "赌场", "PG电子", "电子游艺", "真人视讯", "百家乐",
             "六合彩", "时时彩", "快三", "捕鱼", "老虎机", "体育投注", "赔率", "返水", "彩金",
             "盘口", "滚球", "竞猜", "信用盘", "综合盘", "体育盘", "外围", "太阳城", "威尼斯人",
             "永利", "金沙", "新葡京", "美高梅", "皇冠体育", "bet365", "足球推荐", "篮球推荐",
             "彩票", "视讯", "电子游戏", "投注", "线上娱乐", "线下彩", "足球彩票", "彩民", "大乐透",
             "双色球", "蓝球", "波胆", "加时", "让球", "大小球", "单双", "牛牛", "炸金花", "龙虎",
             "娱乐平台", "电玩城", "赌船", "赌厅", "洗码", "佣金", "代理"]
GAMBLE_RE = re.compile("|".join(re.escape(k) for k in GAMBLE_KW), re.I)

def read_file(p):
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            with open(p, "r", encoding=enc, errors="ignore") as f:
                return f.read()
        except Exception:
            continue
    return ""

def walk(base):
    for dp, dn, fn in os.walk(base):
        dn[:] = [d for d in dn if d not in SKIP_DIR]
        for f in fn:
            ext = os.path.splitext(f)[1].lower()
            if ext not in TEXT_EXT:
                continue
            p = os.path.join(dp, f)
            try:
                if os.path.getsize(p) > MAX_SIZE:
                    continue
            except OSError:
                continue
            yield p

links = {}   # username -> record
domains = collections.defaultdict(lambda: {"count": 0, "sources": set(), "context": "", "gamble": False})
per_repo = collections.Counter()
per_repo_gamble = collections.Counter()

for repo in sorted(os.listdir(BASE)):
    rdir = os.path.join(BASE, repo)
    if not os.path.isdir(rdir):
        continue
    for p in walk(rdir):
        txt = read_file(p)
        if not txt:
            continue
        rel = os.path.relpath(p, rdir).replace("\\", "/")
        # tg links with line context
        for m in TG_RE.finditer(txt):
            u = m.group(1)
            if u.lower() in ("joinchat", "share", "s", "iv", "c"):
                continue
            # context: the line containing it
            ls = txt.rfind("\n", 0, m.start()) + 1
            le = txt.find("\n", m.end())
            if le == -1:
                le = min(len(txt), m.end() + 200)
            ctx = txt[ls:min(le, ls + 400)].strip().replace("\t", " ")[:300]
            g = bool(GAMBLE_RE.search(ctx))
            rec = links.get(u)
            if rec is None:
                links[u] = {"username": u, "url": f"https://t.me/{u}", "context": ctx, "gamble": g,
                            "sources": {f"{repo}:{rel}"}, "hits": set()}
            else:
                rec["sources"].add(f"{repo}:{rel}")
                if g and not rec["gamble"]:
                    rec["gamble"] = True
                    rec["context"] = ctx
            if g:
                for k in GAMBLE_KW:
                    if k.lower() in ctx.lower():
                        links[u]["hits"].add(k)
            per_repo[repo] += 1
            if g:
                per_repo_gamble[repo] += 1
        # domains
        for m in URL_RE.finditer(txt):
            d = m.group(1).lower()
            ds = domains[d]
            ds["count"] += 1
            ds["sources"].add(f"{repo}:{rel}")
        for m in DOMAIN_BARE.finditer(txt):
            d = m.group(1).lower()
            if any(d.endswith(x) for x in ("github.com", "t.me", "w3.org", "googleapis.com", "gstatic.com",
                                            "jquery.com", "cloudflare.com", "jsdelivr.net", "unpkg.com",
                                            "baidu.com", "csdn.net", "qq.com", "weixin.qq.com", "apache.org")):
                continue
            ds = domains[d]
            ds["count"] += 1
            ds["sources"].add(f"{repo}:{rel}")

# 结果落盘
all_rows = sorted(links.values(), key=lambda r: (not r["gamble"], r["username"].lower()))
with open(os.path.join(OUT, "tg_links_all.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["username", "url", "is_gamble_ctx", "gamble_keywords", "context", "sources"])
    for r in all_rows:
        w.writerow([r["username"], r["url"], int(r["gamble"]), ",".join(sorted(r["hits"])),
                    r["context"], "; ".join(sorted(r["sources"])[:5])])

grows = [r for r in all_rows if r["gamble"]]
with open(os.path.join(OUT, "tg_links_gamble.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["username", "url", "gamble_keywords", "context", "sources"])
    for r in grows:
        w.writerow([r["username"], r["url"], ",".join(sorted(r["hits"])), r["context"], "; ".join(sorted(r["sources"])[:5])])

dom_rows = sorted(domains.items(), key=lambda kv: -kv[1]["count"])
with open(os.path.join(OUT, "domains_all.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["domain", "count", "sources"])
    for d, v in dom_rows:
        w.writerow([d, v["count"], "; ".join(sorted(v["sources"])[:3])])

print("total tg usernames:", len(links), "gamble-ctx:", len(grows))
print("total domains:", len(domains))
print("\nper repo tg links / gamble:")
for r, c in per_repo.most_common():
    print(f"  {r:45s} tg={c:6d} gamble={per_repo_gamble[r]:5d}")
print("\n=== gamble sample (top 60) ===")
for r in grows[:60]:
    print(r["username"], "|", ",".join(sorted(r["hits"]))[:30], "|", r["context"][:130])
