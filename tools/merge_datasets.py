# -*- coding: utf-8 -*-
"""汇总交付数据集到 data/"""
import os, re, csv, json, sys, io, collections

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EX = os.path.join(HERE, "extract")
DATA = os.path.join(ROOT, "data")
os.makedirs(DATA, exist_ok=True)

# ---- 1. 合并两批 GitHub 搜索结果 ----
seen = {}
for fn in ("gh_repos.json", "gh_repos2.json"):
    db = json.load(open(os.path.join(HERE, fn), encoding="utf-8"))
    for q, items in db.items():
        for it in items:
            k = it["full_name"]
            if k not in seen:
                seen[k] = dict(it, queries=set())
            seen[k]["queries"].add(q)
with open(os.path.join(DATA, "github_repos_all.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["full_name", "html_url", "stars", "forks", "language", "updated_at", "created_at", "queries", "description"])
    for k, v in sorted(seen.items(), key=lambda kv: -kv[1]["stars"]):
        w.writerow([k, v["html_url"], v["stars"], v["forks"], v["language"], v["updated_at"][:10],
                    v["created_at"][:10], ";".join(sorted(v["queries"])), (v["description"] or "").replace("\n", " ")])
print("repos_all:", len(seen))

# ---- 2. 博彩相关域名：来自 (a) 群组上下文 (b) 仓库描述 ----
DOM = re.compile(r'(?:https?://)?((?:[a-zA-Z0-9-]+\.)+(?:com|net|org|vip|cc|tv|io|top|xyz|club|bet|win|site|online|info|pro|asia|live|app|link|co|la|me|games|casino))')
BAD = re.compile(r'(t\.me|github\.com|w3\.org|google|qq\.com|weixin|baidu|csdn|gmail|youtube|twitter|x\.com|t\.co|facebook|apple\.com|microsoft|cloudflare|jsdelivr|unpkg|jquery|bootstrap|fontawesome)', re.I)
dom = collections.defaultdict(lambda: {"n": 0, "where": set()})

def scan(text, where):
    for m in DOM.finditer(text or ""):
        d = m.group(1).lower().strip(".")
        if BAD.search(d):
            continue
        dom[d]["n"] += 1
        if len(dom[d]["where"]) < 3:
            dom[d]["where"].add(where)

for r in csv.DictReader(open(os.path.join(DATA, "tg_gamble_groups.csv"), encoding="utf-8-sig")):
    scan(r["context"], "tg:" + r["username"])
for fn in ("gh_repos.json", "gh_repos2.json"):
    db = json.load(open(os.path.join(HERE, fn), encoding="utf-8"))
    for q, items in db.items():
        for it in items:
            scan(it.get("description") or "", "repo:" + it["full_name"])
with open(os.path.join(DATA, "gamble_domains.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["domain", "hit_count", "where"])
    for d, v in sorted(dom.items(), key=lambda kv: -kv[1]["n"]):
        w.writerow([d, v["n"], ";".join(sorted(v["where"]))])
print("domains:", len(dom))
print("top domains:")
for d, v in list(sorted(dom.items(), key=lambda kv: -kv[1]["n"]))[:30]:
    print(" ", d, v["n"], list(v["where"])[:2])
