#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
export_group_links.py — 把 data/tg_gamble_groups.csv 的群组链接汇总导出

产物（默认 data/）：
  tg_gamble_group_links.txt        每行一个群链接，去重，共 5157 行（纯链接清单）
  tg_gamble_group_links.csv        url,username,cats,confidence（无 context，便于 Excel 打开）
  tg_gamble_group_links_high.txt   confidence=high 的链接（245）
  links_by_cat/<分类>.txt          按分类拆分；多分类群会出现在多个分类文件里

用法:
  python tools\\export_group_links.py
  python tools\\export_group_links.py --csv data\\tg_gamble_groups.csv --out-dir data
"""
import argparse
import csv
import os
import re
from collections import defaultdict


def safe_cat(c: str) -> str:
    c = (c or "").strip()
    if not c:
        return "其他"
    return re.sub(r'[\\/:*?"<>|\s]+', "", c) or "其他"


def write_lines(path: str, lines: list) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for ln in lines:
            f.write(ln + "\n")


def main():
    ap = argparse.ArgumentParser(description="导出 Telegram 群组链接汇总文件")
    ap.add_argument("--csv", default=os.path.join("data", "tg_gamble_groups.csv"))
    ap.add_argument("--out-dir", default="data")
    args = ap.parse_args()

    with open(args.csv, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    # 去重保序
    urls, seen = [], set()
    high_urls = []
    by_cat = defaultdict(list)
    for r in rows:
        u = (r.get("url") or "").strip()
        if not u or u in seen:
            continue
        seen.add(u)
        urls.append(u)
        if (r.get("confidence") or "").strip().lower() == "high":
            high_urls.append(u)
        for c in (r.get("cats") or "").split(","):
            k = safe_cat(c)
            if u not in by_cat[k]:
                by_cat[k].append(u)

    out = args.out_dir
    os.makedirs(out, exist_ok=True)

    p_txt = os.path.join(out, "tg_gamble_group_links.txt")
    write_lines(p_txt, urls)

    p_csv = os.path.join(out, "tg_gamble_group_links.csv")
    with open(p_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["url", "username", "cats", "confidence"])
        w.writeheader()
        for r in rows:
            w.writerow({k: (r.get(k) or "") for k in ("url", "username", "cats", "confidence")})

    p_high = os.path.join(out, "tg_gamble_group_links_high.txt")
    write_lines(p_high, high_urls)

    cat_dir = os.path.join(out, "links_by_cat")
    os.makedirs(cat_dir, exist_ok=True)
    cat_counts = {}
    for k, v in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
        write_lines(os.path.join(cat_dir, k + ".txt"), v)
        cat_counts[k] = len(v)

    print(f"源文件: {args.csv}  行数={len(rows)}  唯一链接={len(urls)}")
    print(f"[1] {p_txt}  ({len(urls)} 行)")
    print(f"[2] {p_csv}  ({len(rows)} 行 + 表头)")
    print(f"[3] {p_high}  ({len(high_urls)} 行)")
    print(f"[4] {cat_dir}\\*.txt  ({len(cat_counts)} 个分类文件)")
    for k, v in cat_counts.items():
        print(f"    {k}.txt  {v}")
    print("示例前 3 条:", urls[:3])


if __name__ == "__main__":
    main()
