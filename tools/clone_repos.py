# -*- coding: utf-8 -*-
"""clone_repos.py — 批量浅克隆 Telegram 导航类仓库到 .slb-scratch/repos/（供 extract_tg_links.py / extract_gamble_sections.py 使用）

用法:
  python tools/clone_repos.py
  python tools/clone_repos.py owner/repo1 owner/repo2 -o .slb-scratch/repos
"""
import argparse
import concurrent.futures
import os
import subprocess
import sys

DEFAULT_REPOS = [
    "itgoyo/TelegramGroup", "TGrpg/awesome-telegram", "tgnav/tgnav.github.io",
    "tmeseoi/telegram.github.io", "houyushan/telegram-groups-search",
    "telegeam/telegeam.github.io", "TG-NAV/tg-nav.github.io", "redkio/Telegramchannel",
    "bbstom/TelegramGroup", "itgoyo/itgoyo.github.io", "hauthuy5952448/tg250",
    "tgdianbao/tgdianbao.github.io", "Aizaren/Telegram", "hwanz/telegram",
    "thedevs-network/tgdr", "jqs7/Jqs7Bot", "edogab33/telegram-groups-crawler",
    "a232319779/NextBSpiders", "rooktwo/rectg",
]


def clone(args):
    repo, root = args
    name = repo.replace("/", "__")
    dst = os.path.join(root, name)
    if os.path.isdir(dst):
        return repo, "exists"
    url = f"https://github.com/{repo}.git"
    try:
        r = subprocess.run(["git", "clone", "--depth", "1", "-q", url, dst],
                           capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            return repo, "ERR " + (r.stderr or "")[:200]
        size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(dst) for f in fs)
        return repo, f"ok {size / 1024 / 1024:.1f}MB"
    except Exception as e:
        return repo, f"ERR {e}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repos", nargs="*", help="owner/repo，缺省用内置 19 个导航仓库")
    ap.add_argument("-o", "--out", default=os.path.join(".slb-scratch", "repos"))
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    repos = args.repos or DEFAULT_REPOS
    os.makedirs(args.out, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        for repo, st in ex.map(clone, [(r, args.out) for r in repos]):
            print(f"{repo:45s} {st}", flush=True)


if __name__ == "__main__":
    main()
