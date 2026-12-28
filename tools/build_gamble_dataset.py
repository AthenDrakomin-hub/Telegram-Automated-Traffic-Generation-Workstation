# -*- coding: utf-8 -*-
"""汇总博彩类 Telegram 群组/频道清单：上下文命中 + 分节命中，合并去重并分类"""
import os, re, csv, sys, io, collections

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.join(HERE, "extract")
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data")
os.makedirs(DATA, exist_ok=True)

# 分节标题白名单：必须明确是博彩/棋牌/彩票类板块
SEC_OK = re.compile(r'(博彩|菠菜|棋牌|彩票|六合彩|娱乐城|赌场|真人|快三|体育|电竞|竞猜|投注|盘口|彩金|网赚.*(bc|cp|qp)|(bc|cp|qp).*网赚|BC群|bc群|六合|棋牌群|彩票群|博彩群)', re.I)
SEC_BAD = re.compile(r'(外围|色情|约炮|楼凤|修车|少妇|萝莉|嫖|福利|av|成人|机场|节点|vpn|SCP|SubConverter|谷歌|GCP|BBC|CPRC|Kementerian|健康|医生)', re.I)

rows = {}  # username -> dict

def add(u, url, cat, ctx, src):
    if u in rows:
        rows[u]["sources"].add(src)
        if len(ctx) > len(rows[u]["context"]):
            rows[u]["context"] = ctx
        return
    rows[u] = {"username": u, "url": url, "category": cat, "context": ctx[:300], "sources": {src}}

# 1) 上下文命中强关键词
p = os.path.join(EX, "tg_links_gamble_strong.csv")
for r in csv.DictReader(open(p, encoding="utf-8-sig")):
    add(r["username"], r["url"], "ctx", r["context"], r["sources"].split(";")[0].strip())

# 2) 分节命中（section 需通过白名单 + 黑名单过滤）
p = os.path.join(EX, "tg_links_gamble_sections.csv")
sec_ok_n = 0
for r in csv.DictReader(open(p, encoding="utf-8-sig")):
    sec = r["section"]
    if not SEC_OK.search(sec) or SEC_BAD.search(sec):
        continue
    sec_ok_n += 1
    add(r["username"], r["url"], "section:" + sec[:30], r["context"], r["source"])
print("section rows passed filter:", sec_ok_n, "-> merged unique:", len(rows))

# 3) 分类
def classify(rec):
    t = (rec["context"] or "") + " " + rec["category"]
    cats = []
    if re.search(r'棋牌|qp', t, re.I): cats.append("棋牌")
    if re.search(r'彩票|六合|快三|时时彩|时时|pk10|北京赛车|开奖|大乐透|双色球', t, re.I): cats.append("彩票")
    if re.search(r'体育|足球|篮球|电竞|竞猜|投注|让球|滚球|盘口|波胆', t, re.I): cats.append("体育")
    if re.search(r'真人|视讯|捕鱼|老虎机|电子游艺|PG电子|电玩城|百家乐|炸金花|牛牛|龙虎', t, re.I): cats.append("真人/电子")
    if re.search(r'博彩|菠菜|娱乐城|赌场|BC|综合盘|信用盘|体育盘|菠菜|洗码|返水|彩金|上分|下分', t, re.I): cats.append("综合博彩")
    return ",".join(dict.fromkeys(cats)) or "其他"

for rec in rows.values():
    rec["cats"] = classify(rec)

out = os.path.join(DATA, "tg_gamble_groups.csv")
with open(out, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["username", "url", "cats", "confidence", "context", "source"])
    for rec in sorted(rows.values(), key=lambda r: r["username"].lower()):
        w.writerow([rec["username"], rec["url"], rec["cats"],
                    "high" if rec["category"] == "ctx" else "medium",
                    rec["context"].replace("\n", " ")[:250], "; ".join(sorted(rec["sources"])[:2])])
print("wrote", out, len(rows))

c = collections.Counter()
for rec in rows.values():
    for k in rec["cats"].split(","):
        c[k] += 1
print(c.most_common())
print("\n=== sample 30 ===")
for rec in list(rows.values())[:30]:
    print(rec["username"], "|", rec["cats"], "|", rec["context"][:100])
