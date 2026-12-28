#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
github_repo_search.py — GitHub 仓库检索（限速 + 退避重试 + 断点续跑）

用法:
  python tools/github_repo_search.py --queries tools/queries_gamble.txt --out .slb-scratch/gh_repos.json
  python tools/github_repo_search.py -q "telegram 博彩" -q "搏彩 源码" --out .slb-scratch/gh_repos3.json

说明:
  - GitHub Search API 未认证限速 10 次/分钟，脚本每查询间隔 6.5s，遇 403/429 读 X-RateLimit-Reset 等待
  - 结果按 query 存 JSON，重复运行自动跳过已完成的 query（断点续跑）
  - 未认证上限 60 次/小时；如频繁撞限速，可设环境变量 GITHUB_TOKEN 走认证（30 次/分钟）
"""
import argparse
import json
import os
import time
import requests


def gh_search(q, per_page=30):
    token = os.environ.get("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "slb-agent-github-search"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for _ in range(5):
        r = requests.get(
            "https://api.github.com/search/repositories",
            params={"q": q, "sort": "stars", "order": "desc", "per_page": per_page},
            headers=headers, timeout=30,
        )
        if r.status_code in (403, 429):
            reset = r.headers.get("X-RateLimit-Reset")
            try:
                wait = max(15, int(float(reset) - time.time()) + 2) if reset else 60
            except Exception:
                wait = 60
            print(f"  [rate-limit] {r.status_code}, wait {min(wait, 120)}s", flush=True)
            time.sleep(min(wait, 120))
            continue
        r.raise_for_status()
        return r.json()
    return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", help="关键词文件（每行一个）")
    ap.add_argument("-q", "--query", action="append", default=[], help="单个关键词，可重复")
    ap.add_argument("--out", default=".slb-scratch/gh_repos.json")
    ap.add_argument("--per-page", type=int, default=30)
    ap.add_argument("--interval", type=float, default=6.5)
    args = ap.parse_args()

    queries = list(args.query)
    if args.queries:
        queries += [l.strip() for l in open(args.queries, encoding="utf-8") if l.strip()]
    queries = list(dict.fromkeys(queries))
    if not queries:
        ap.error("没有关键词：用 --queries 或 -q 提供")

    db = json.load(open(args.out, encoding="utf-8")) if os.path.exists(args.out) else {}
    for i, q in enumerate(queries):
        if q in db:
            continue
        try:
            d = gh_search(q, args.per_page)
        except Exception as e:
            print(f"[ERR] {q}: {e}", flush=True)
            time.sleep(15)
            continue
        items = d.get("items", [])
        db[q] = [{
            "full_name": it["full_name"], "html_url": it["html_url"],
            "description": (it.get("description") or "")[:600],
            "stars": it["stargazers_count"], "forks": it["forks_count"],
            "updated_at": it["updated_at"], "language": it.get("language"),
            "created_at": it.get("created_at"),
        } for it in items]
        print(f"[{i+1}/{len(queries)}] {q} -> total={d.get('total_count')} got={len(items)}", flush=True)
        json.dump(db, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        time.sleep(args.interval)
    print("DONE", sum(len(v) for v in db.values()), "hits ->", args.out, flush=True)


if __name__ == "__main__":
    main()
