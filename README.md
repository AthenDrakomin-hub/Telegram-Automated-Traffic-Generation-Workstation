# GitHub × Telegram 博彩群组情报 & 自动拉人 Bot 调研报告

生成时间：2026-12-28 ｜ 仓库：Telegram-Automated-Traffic-Generation-Workstation（Telegram 自动化流量生成工作站）

---

## 1. 概述

围绕两个目标做了两轮 GitHub 公开数据采集：

1. **Telegram 博彩/电子类群组、平台网址、域名**：用 76 个中英文关键词调 GitHub Search API，去重得到 **627 个仓库**；从中挑出 18 个 Telegram 导航/群组聚合仓库做浅克隆（约 245 MB），正则抽取 `t.me` 链接 18,675 个去重 username，其中 **博彩相关 5,157 个**（高置信上下文命中 245 个 + 导航站博彩分节命中 4,912 个）；同时抽出 **217 个域名**（含噪声，博彩推广域名精筛后约 20 个）。
2. **自动提取群成员并拉到自己群的开源工具**：筛出 **48 个** member scraper / member adder 开源项目，Top 3 为 `th3unkn0n/TeleGram-Scraper`（1687★）、`AbirHasan2005/TelegramScraper`（724★）、`saifalisew1508/Telegram-Members-Adder`（719★）。另交付自研一体化脚本 `scripts/tg_member_tool.py`（Telethon，抓成员 → CSV → 邀请入群，带限速/去重/断点/多 session 轮换）。

> 结论先行：GitHub 上「导航站 README + 博彩推广 spam 仓库」是中文 Telegram 博彩群组/域名的两大来源；「抓其他群成员 → 拉自己群」在开源界全部是 **Telethon/Pyrogram 用户账号（userbot）** 方案，Telegram 官方 Bot API 拿不到群成员列表。

---

## 2. 范围与方法

### 2.1 关键词（76 个，见 `tools/queries_gamble.txt`）

| 批次 | 示例关键词 | 命中去重 |
| --- | --- | ---: |
| 第 1 批（42 个） | telegram 博彩 / telegram 棋牌 / telegram 群组 导航 / 博彩 网址 / 棋牌 电子 网址 / telegram member adder / telegram member scraper / telegram auto add member / telegram bulk invite / telegram 自动 拉人 / 太阳城 / PG电子 网址 … | 428 |
| 第 2 批（34 个） | 娱乐城 / 博彩 源码 / 棋牌 源码 / 六合彩 / 综合盘 / 信用盘 / 体育盘 / 视讯 源码 / PG电子 源码 / 菠菜 搭建 / 博彩 代理 / 博彩 API … | 214 |

去重后共 **627 个仓库**（`data/github_repos_all.csv`）。

### 2.2 导航仓库浅克隆（`git clone --depth 1`，18 个）

`itgoyo/TelegramGroup`、`TGrpg/awesome-telegram`、`tgnav/tgnav.github.io`、`tmeseoi/telegram.github.io`、`houyushan/telegram-groups-search`、`telegeam/telegeam.github.io`、`TG-NAV/tg-nav.github.io`、`redkio/Telegramchannel`、`bbstom/TelegramGroup`、`itgoyo/itgoyo.github.io`、`hauthuy5952448/tg250`、`tgdianbao/tgdianbao.github.io`、`Aizaren/Telegram`、`hwanz/telegram`、`thedevs-network/tgdr`、`jqs7/Jqs7Bot`、`edogab33/telegram-groups-crawler`、`a23231977/NextBSpiders`、`rooktwo/rectg`

### 2.3 解析管线

```
GitHub Search API（6.5s/次，403/429 读 X-RateLimit-Reset 等待）
   └─ 627 仓库 → 选导航站 → git clone --depth 1
        └─ 遍历 .md/.txt/.json/.html/.csv（< 8MB，跳过 .git/node_modules/images）
             ├─ 正则 t\.me/(?:joinchat/|\+)?([A-Za-z0-9_]{4,64}) → 取该行 300 字上下文
             ├─ 上下文命中博彩强关键词（菠菜/棋牌/娱乐城/六合彩/返水/盘口/牛牛…）→ 高置信
             ├─ 分节标题命中（"telegram博彩群组""棋牌群组""BC群组" 等）→ 中置信
             └─ 域名：URL 正则 + 裸域名正则（过滤 github/t.me/google 等）
```

### 2.4 分类规则

按上下文/分节标题打标签（可多标签）：`综合博彩`、`棋牌`、`彩票`、`体育`、`真人/电子`、`其他`。

---

## 3. 资产清单（产出文件）

| 文件 | 大小 | 行数 | 说明 |
| --- | ---: | ---: | --- |
| `data/github_repos_all.csv` | 241 KB | 627 | 两批检索去重后的全部仓库（stars/语言/时间/命中关键词） |
| `data/tg_gamble_groups.csv` | 1.1 MB | 5,157 | **博彩相关 Telegram 群组/频道**（username、url、分类、置信度、上下文、来源） |
| `data/gamble_domains.csv` | 8 KB | 217 | 从群上下文+仓库描述抽出的域名（含噪声，按命中次数排序） |
| `data/repo_desc_contacts.csv` | 14 KB | 27 | 博彩推广 spam 仓库的描述 → 提炼出的域名 / t.me 联系人 |
| `data/tg_member_bot_projects.csv` | 13 KB | 48 | 拉人 bot 开源项目清单（star、语言、功能备注） |
| `data/tg_gamble_group_links.txt` | 123 KB | 5,157 | 群链接纯清单（每行一个 `https://t.me/...`，去重） |
| `data/tg_gamble_group_links.csv` | 289 KB | 5,157 | 链接 + username + cats + confidence（无 context，Excel 可直接开） |
| `data/tg_gamble_group_links_high.txt` | 5.6 KB | 245 | `confidence=high` 的高置信度链接 |
| `data/links_by_cat/*.txt` | — | 6 个文件 | 按分类拆分：综合博彩 2,632 / 棋牌 1,363 / 彩票 833 / 体育 765 / 真人电子 726 / 其他 337 |
| `scripts/tg_member_tool.py` | 24 KB | — | 自研 Telethon 工具：resolve / scrape / merge / invite / stats |
| `scripts/tg_pull_workflow.py` | 21 KB | — | 自动拉人工作流执行端（userbot；单次 / 队列 / `--watch`） |
| `scripts/tg_pull_bot.py` | 22 KB | — | Bot 控制端（`/pull` `/queue` `/status` `/results` `/cancel`；`--selftest`） |
| `tools/*.py` | — | — | 本次采集用脚本（GitHub 搜索、链接抽取、分节抽取、分类、汇总、链接导出） |
| `tools/queries_gamble.txt` | — | 76 | 关键词表 |
| `docs/PROJECT_GOAL_AND_PROMPT.md` | 11 KB | — | v1.0 项目目标书 + 开发提示词 |
| `tests/` | — | — | 离线测试：`test_queue_unit.py`、`test_integration_bot_workflow.py` |

---

## 4. 发现

### 4.1 群组数据的来源分布（按仓库的链接贡献）

| 仓库 | stars | t.me 命中(含重复) | 博彩上下文命中 |
| --- | ---: | ---: | ---: |
| houyushan/telegram-groups-search | 733 | 71,236 | 709 |
| redkio/Telegramchannel | 133 | 2,901 | 6 |
| tmeseoi/telegram.github.io | 745 | 2,772 | 536 |
| itgoyo/TelegramGroup | 7,173 | 2,274 | 2 |
| tgnav/tgnav.github.io | 1,146 | 2,026 | 3 |
| TG-NAV/tg-nav.github.io | 65 | 978 | 1 |
| rooktwo/rectg | 9,696 | 654 | 0（站规把赌博列入黑名单） |
| tgdianbao/tgdianbao.github.io | 0 | 623 | 0 |
| telegeam/telegeam.github.io | 140 | 613 | 1 |
| Aizaren/Telegram | 742 | 510 | 14 |
| itgoyo/itgoyo.github.io | 65 | 506 | 0 |
| TGrpg/awesome-telegram | 2,595 | 203 | 0 |

**结论**：`tmeseoi/telegram.github.io`、`houyushan/telegram-groups-search` 是最集中的博彩群来源（README 内按「telegram博彩群组 / 棋牌群组 / bc群组 / 小视频带棋牌群组 / 三方支付BC」等分节列群）；`rooktwo/rectg` 收录 678 个正规群但主动把赌博类拉黑，不含博彩数据。

### 4.2 博彩群组清单结构（5,157 条）

分类计数（一条可多标签）：

| 标签 | 条数 |
| --- | ---: |
| 综合博彩（BC/菠菜/娱乐城/综合盘/返水彩金/上分下分） | 2,632 |
| 棋牌（棋牌/QP） | 1,363 |
| 彩票（彩票/六合彩/时时彩/快三/北京赛车） | 833 |
| 体育（体育/足球/电竞/投注/盘口/滚球） | 765 |
| 真人/电子（真人视讯/百家乐/牛牛/炸金花/老虎机/PG电子/捕鱼） | 726 |
| 其他 | 337 |

置信度：`high`=245 条（行上下文直接出现博彩强关键词）；`medium`=4,912 条（来自博彩类分节标题）。

典型子类（从上下文可见）：
- **行业/招商/代理**：`bcdlzs`（博彩行业代理招商群）、`ag8zllm`（AG亚游代理招商）、`wx` 类「卡发/劫持/运营商数据」灰产群
- **交流/资讯**：`bcshequ`（全球博彩社区 dongsen.cc）、`betasia88`（博彩行业新闻）、`bclm007` / `BCLM0015` / `bocailianmeng`（菠菜联盟矩阵）、`bodu365bocai`（博度）
- **包网/支付**：`bwjl51`（东南亚包网交流群）、`amjwg`（支付通道 BC/QP/彩票）、`feishuzhifu123`（三方支付通道 BC 接口）
- **棋牌/彩票/六合彩玩法**：`AG13888`（极速赛车/加拿大28/时时彩/牛牛）、`agwaiwei` 等
- **海外招聘/人事**：`dongnanyahangyejiaoliu`、`yabozhaopinyabo`（乐鱼体育招聘）
- **电子/真人娱乐**：`xy80net`（信游娱乐：博彩/棋牌/真人/体育/电竞/老虎机/捕鱼）

### 4.3 博彩平台域名 / 节点

`data/gamble_domains.csv` 共 217 个域名（含 `wa.me`、`reurl.cc`、`telega.io` 等短链/工具域名噪声）。**精筛出博彩平台/入口域名**（来自 spam 仓库描述与群上下文）：

| 域名 | 命中 | 来源 / 说明 |
| --- | ---: | --- |
| xs10510.com | 33 | 新盛娱乐 注册入口（`Yiyi369813/-*`、`xinshengjiancheng-pixel/-` 共 6 个 spam 仓库） |
| 376838.com | 8 | 创联娱乐 / 创联沙巴体育 平台入口（`zdn200dali/-`、`clylpt/-`） |
| xs9216.com / xs8133.com / js8824.vip | 6 / 1 / 1 | 新盛娱乐 备线（`xinshengjiancheng-pixel/*`） |
| 211671.com / sts805.com | 4 / 4 | 华纳国际圣淘沙 注册入口 / 综合盘（`ytungs477-sudo/*`） |
| 05311.cc | 1 | 腾龙国际娱乐（`tonglongke/-`） |
| 979997.tv / xsj115.cc | 1 / 1 | 百家乐 / PG电子 网址（`QQ1326874092/-`） |
| macau778.com | 1 | 皇冠博彩网址（`we45698uiyturdtfy/tops-12683434`） |
| ym7k.com | 1 | 博彩推广（`poiuy5999/-7k-2025---23`） |
| dz.vcplm.com / www.vcplm.com | 7 / 5 | 菠菜联盟矩阵群内引流的菲律宾园区站（`BCLM0011` 等） |
| doracat.xyz | 4 | 菠菜资讯矩阵（`Anniede` / `anybody07` / `mimijidi07`） |
| tggroups.site | 5 | 群组导航站（`aha-woo/telegram_channel_collect`） |
| dongsen.cc | — | 全球博彩社区（bcshequ 群描述） |
| bodu365.com / bodu365.co | — | 博度 菠菜行业资讯（`bodu365` / `bodu365bocai`） |

**SEO spam 仓库模式**（同一域名反复出现的 0★ 仓库，描述里堆关键词+网址）：
`Yiyi369813/-`、`Yiyi369813/-7`、`Yiyi369813/-h`、`Yiyi369813/-1`、`xinshengjiancheng-pixel/-`、`xinshengjiancheng-pixel/-2374756511`、`ytungs477-sudo/-211671.com-sts805.com-...`、`tonglongke/-`、`clylpt/-`、`zdn200dali/-`、`QQ1326874092/-`、`we45698uiyturdtfy/tops-12683434`、`8xbet11/bet365`

### 4.4 拉人 Bot / 群成员采集开源项目（48 个）

完整清单见 `data/tg_member_bot_projects.csv`，Top 15：

| # | 仓库 | stars | 语言 | 能力 |
| --- | --- | ---: | --- | --- |
| 1 | th3unkn0n/TeleGram-Scraper | 1687 | Python | CLI 抓群成员（含隐藏成员选项） |
| 2 | AbirHasan2005/TelegramScraper | 724 | Python | 抓成员+加人+批量私信+群搜索，菜单式 CLI |
| 3 | saifalisew1508/Telegram-Members-Adder | 719 | Python | Telethon session 管理+菜单加人 |
| 4 | south1907/addmember-telegram | 293 | Python | 源群成员 → 目标群（迁移） |
| 5 | erfan4lx/Telegram-Channel-Member-Scraper | 167 | Python | 抓频道成员拉入群/频道（偏推广） |
| 6 | CallToSta/TG-All-In-One-Tool | 165 | Python | GUI 全家桶：抓成员(含隐藏)/加人/私信/克隆/转发（闭源可执行文件） |
| 7 | tanim0la/telegramAdder | 154 | Python | 抓任意群成员 → 加到自己群/频道；README 写明**单账号频道 200、群 50、需先转超级群** |
| 8 | wfl123/Telegram | 140 | — | 抓群成员+聊天记录+用户所加群，多账号轮换加群 |
| 9 | saifalisew1508/TelegramAdderTool | 139 | Python | Pyrogram 批量加人/抓成员（已停更） |
| 10 | sajjad-021/Telegram-Marketing-Software | 139 | — | Telegram 营销软件合集 |
| 11 | YafetGetu/telegram-member-scraper-adder | 126 | Python | Telethon 抓成员 CSV + 多账号加人 |
| 12 | amanbytes/auto-add-members-in-telegram-groups-and-channels | 100 | Python | 导出 CSV + 自动加人（需目标群管理员） |
| 13 | oxbaimao/whitecat-tg-assistant-commercial-build | 90 | — | 白猫营销系统：多账号、群成员采集、关键词监控、群发、AI 炒群 |
| 14 | DenizShabani/TelegramMassDMBot | 72 | Python | 多账号抓公开群成员 + 批量私信 |
| 15 | Er-Simon/Telegram-Member-Booster | 52 | Python | Telethon 拉人 bot：从其他群拉成员进你的群 |

其余还有 `Frex-IQ/TelegramMemberAdder`（分批+多账号防限速）、`BlackFoxTM/Tadder`（`--ex` 抓人 / `--add` 加人）、`ivanstruk/telegram-member-scraper`（每群一个 CSV）、`erfan4lx/Telegram-Bulk-Member-Adder-V2`（Windows GUI 多账号按 User-Id 加人）、`TheKoroushAsadi/...-chrome-extension`（Chrome 扩展抓成员姓名/username/bio）等。

### 4.5 Telegram 侧技术约束（决定「自动拉人」能不能成）

1. **官方 Bot API 不能读群成员列表**，也没有「把某人拉进另一个群」的接口 → 所有「自动提取其他群用户并拉人」的工具本质都是 **userbot**（Telethon / Pyrogram 用个人账号的 API ID + session）。开源项目里 `Er-Simon/Telegram-Member-Booster`、`Frex-IQ/TelegramMemberAdder` 等都需要你提供 session 文件或手机号登录。
2. **抓成员**：`client.iter_participants(entity, aggressive=True)`；只能抓**自己已加入**的群（公开群需先 join），且对「隐藏成员」的群、非管理员在广播频道里基本抓不到完整列表。
3. **拉人（两种接口）**：
   - 超级群/频道：`channels.InviteToChannelRequest(channel, [InputUser])` —— **当前账号需是该群管理员**，且对方隐私设置允许被拉；
   - 普通群（非超级群）：`messages.AddChatUserRequest(user_id, fwd_limit)`；先转超级群才能用前者（tanim0la README 明确写了）。
4. **风控错误码（脚本已逐个捕获）**：`UserPrivacyRestrictedError`（对方隐私限制，最常见的失败）、`UserNotMutualContactError`、`UserChannelsTooMuchError`、`UserKickedError`、`PeerFloodError`（账号被限流，需停用该 session）、`FloodWaitError`（等待 N 秒）、`ChatAdminRequiredError`（没管理员权限）。
5. **配额经验值**：单账号每天可成功添加的量很小（社区写法 40–50/天，且要长间隔随机睡眠），频道 200 / 群 50 是 tanim0la 在 README 里给出的数字；实际以 Telegram 返回为准。多账号轮换 + 慢速是唯一能稳的方式，但撞 `PeerFlood` 就基本要歇几天。

### 4.6 自研一体化脚本 `scripts/tg_member_tool.py`

| 子命令 | 作用 | 关键参数 |
| --- | --- | --- |
| `resolve` | 解析 @username / t.me 链接 / 数字 ID | — |
| `scrape` | 抓成员 → CSV（append + `user_id` 去重，断点续抓） | `--from-csv data/tg_gamble_groups.csv --limit-groups 50`、`--delay 2 --page 200 --group-delay 3` |
| `merge` | 合并多个 CSV 去重 | `merge a.csv b.csv -o data/all_members.csv` |
| `invite` | 邀请 CSV 成员进目标群 | `--target "@mygroup"`、`--min-delay 45 --max-delay 120`、`--max-per-day 45`、`--limit N`、`--dry-run`、`--sessions a,b` |
| `stats` | 统计邀请状态（按天/按状态） | `--state logs/invite_state.jsonl` |

**脚本内建策略**：`FloodWaitError` → 自动等待 `seconds+5` 后重试；`PeerFloodError` → 标记当前 session 停用并切下一个；所有尝试写入 `logs/invite_state.jsonl`（状态 `ok / privacy / not_mutual / too_much / kicked / deactivated / already / floodwait / peerflood / no_admin / error`），重跑自动跳过已成功的 `user_id`；`--max-per-day` 按状态文件中的当天 `ok` 数限流；每用户之后随机 sleep `min-delay~max-delay`。

用法：

```powershell
# 0) 凭据（https://my.telegram.org/apps）
$env:TELEGRAM_API_ID="1234567"; $env:TELEGRAM_API_HASH="xxxxxxxxxxxxxxxx"

# 1) 先看群信息
python scripts\tg_member_tool.py resolve "@somegroup"

# 2) 从 data/tg_gamble_groups.csv 里前 50 个群抓成员 -> data/scraped_members.csv
python scripts\tg_member_tool.py scrape --from-csv data\tg_gamble_groups.csv --limit-groups 50 --out data\scraped_members.csv

# 3) 合并多个来源
python scripts\tg_member_tool.py merge data\scraped_members.csv data\a.csv -o data\all_members.csv

# 4) 预演（不真加）
python scripts\tg_member_tool.py invite --csv data\all_members.csv --target "@mygroup" --dry-run --limit 20

# 5) 正式邀请（多 session 轮换 + 每日上限 + 随机间隔）
python scripts\tg_member_tool.py invite --csv data\all_members.csv --target "@mygroup" --sessions s1,s2,s3 --max-per-day 45 --min-delay 45 --max-delay 120

# 6) 查看进度
python scripts\tg_member_tool.py stats
```

---

## 5. 自动拉人工作流（第 2 轮交付：Workflow + Bot 控制端）

### 5.1 结论：能做成，但执行面必须是 userbot

**能做，且已全部交付并通过离线自测。** 两个 Telegram 侧硬约束决定了它的形态：

1. 官方 Bot API **不能读群成员列表、也不能把用户拉进群**（`getChatMember` 只能查单个，`createChatInviteLink` 只能生成链接）→ 抓成员 / 邀请只能由 **userbot**（个人账号 Telethon + API_ID/API_HASH + session）执行。
2. 邀请成功需要：目标群是 **userbot 账号担任管理员**（或有 `invite_users` 权限）的超级群/频道，或普通群；且对方隐私设置允许被拉（`UserPrivacyRestrictedError` 是最常见失败）。

因此拆成「控制面 / 执行面」两层，中间用一个 JSONL 队列解耦：

```text
管理员 ── /pull @源群 @目标群 30 ──▶ tg_pull_bot.py（Bot API 长轮询，仅写队列）
                                          │  tasks/queue.jsonl（JSONL 追加）
                                          ▼
              tg_pull_workflow.py --queue tasks/queue.jsonl --watch
              userbot（Telethon）：加入源群 → iter_participants 抓成员 → 校验目标群管理员 →
              去重 → 限速逐个邀请（InviteToChannelRequest / AddChatUserRequest）
                                          │  tasks/results.jsonl
                                          │  logs/invite_state.jsonl（逐用户状态，跨任务去重）
                                          │  logs/pull_reports/pull_<id>_<ts>.json
                                          ▼
                       Bot /status、/results 回显；/queue、/cancel 管理队列
```

### 5.2 两条使用路径

**路径 A：命令行单次（最短闭环）**

```powershell
# 凭据：https://my.telegram.org/apps
$env:TELEGRAM_API_ID="1234567"; $env:TELEGRAM_API_HASH="xxxxxxxxxxxxxxxx"

# 1) 预演：只抓源群成员 + 列候选，不邀请
python scripts\tg_pull_workflow.py --source "@some_source_group" --target "@my_target_group" --limit 30 --dry-run

# 2) 正式：抓成员 → 邀请 30 个（默认每日 45、每用户随机 45~120s）
python scripts\tg_pull_workflow.py --source "@some_source_group" --target "@my_target_group" --limit 30

# 3) 私密源群用邀请链接（t.me/+hash 会自动 ImportChatInviteRequest 加入）
python scripts\tg_pull_workflow.py --source "t.me/+AbCdEfGhIjK" --target "@my_target_group" --limit 20
```

**路径 B：Bot 入队 + userbot 消费（常驻工作流）**

```powershell
# 终端 1 —— Bot 控制端（控制面；token 找 @BotFather，数字 id 找 @userinfobot）
$env:TG_BOT_TOKEN="123456789:ABCdef..."; $env:TG_BOT_ADMIN_IDS="111111111"
python scripts\tg_pull_bot.py

# 终端 2 —— userbot 消费端（执行面，常驻：空闲时每 30s 重读队列）
$env:TELEGRAM_API_ID="1234567"; $env:TELEGRAM_API_HASH="xxxxxxxxxxxxxxxx"
python scripts\tg_pull_workflow.py --queue tasks\queue.jsonl --watch --interval 30

# 定时任务替代 watch（Windows 计划任务每 5 分钟跑一次）：
# python scripts\tg_pull_workflow.py --queue tasks\queue.jsonl --once
```

然后在 Telegram 里给 bot 发命令：

```text
/pull @some_source_group @my_target_group 30      入队（limit=30）
/pull t.me/+AbCdEfGhIjK @my_target_group 20 dryrun   入队预演，只抓不邀
/queue                                            看队列
/status                                           各状态计数 + 最近结果
/results 5                                        最近 5 条执行结果
/cancel 20261228203717-f8f3a5                     取消 pending/running 任务
/help                                             帮助
```

Bot 只「收命令 → 写 `tasks/queue.jsonl`」和「读 `tasks/results.jsonl` → 回消息」，**不连 userbot、不碰成员**；所有命令仅 `TG_BOT_ADMIN_IDS` 白名单内的数字 id 可用，其余一律回「无权使用」。

### 5.3 组件与文件

| 文件 | 角色 | 说明 |
| --- | --- | --- |
| `scripts/tg_pull_workflow.py` | 执行面（userbot） | 单次 `--source/--target` 或队列 `--queue`；`--watch` 常驻、`--once` 处理一个即退、`--list-queue` 离线看队列 |
| `scripts/tg_pull_bot.py` | 控制面（Bot） | `getUpdates` 长轮询；`/pull /queue /status /results /cancel /help`；`--selftest` 离线自测；`--once` 调试 |
| `tasks/queue.jsonl` | 任务队列 | JSONL 追加；状态 `pending → running → done / failed / cancelled` |
| `tasks/results.jsonl` | 结果日志 | 每个任务一行 JSON（`ok/fail/skip/scraped/candidates/reasons/...`） |
| `tasks/bot_offset.txt` | Bot offset | 避免重启重复处理 update |
| `logs/invite_state.jsonl` | 邀请状态 | 逐用户一行；`status=ok` 的 `user_id` 跨任务不再邀请；当天 `ok` 数用于每日上限 |
| `logs/pull_reports/pull_<id>_<ts>.json` | 单任务报告 | 源/目标标题、抓取数、成功/失败/跳过、原因分布 |
| `data/members_<源名>.csv` | 源群成员表 | `MEMBER_FIELDS`：src_group,user_id,access_hash,username,first_name,last_name,phone,is_bot,is_premium,status,last_seen |

### 5.4 单任务执行流程（`run_task`）

1. `ensure_source`：解析源群（`@username` / `t.me/xxx` / `t.me/+hash` / 数字 id）；未加入则 `JoinChannelRequest`，邀请链接走 `ImportChatInviteRequest(hash)`（`--no-join` 关闭自动加群）。
2. `scrape_source`：`iter_participants(aggressive=True)` 抓成员 → `data/members_<源名>.csv`（`user_id` 去重 append、跳过 bot、`--scrape-max 500` 封顶、每 100 条 flush）。
3. `prepare_target`：目标必须是 `@username`；校验 `is_admin / is_creator / invite_users`，不满足直接 fail（错误进 `tasks/results.jsonl`，不浪费邀请）。
4. `invite_candidates`：跳过状态文件里已 `ok` 的 `user_id` → 取 `--limit` 个 → 逐个 `invite_user`（超级群 `InviteToChannelRequest`，普通群 `AddChatUserRequest`）→ 每用户后 `random.uniform(min_delay, max_delay)` 睡眠。
5. 落盘：`tasks/results.jsonl`（结果摘要）+ `logs/pull_reports/pull_<id>_<ts>.json` + `logs/invite_state.jsonl`（逐用户状态）。

### 5.5 `tg_pull_workflow.py` 参数表

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--source` / `--target` | — | 单次模式必填（源：@name / t.me/name / t.me/+hash；目标：@name） |
| `--limit` | 30 | 本次最多邀请数 |
| `--scrape-max` | 500 | 本次最多新抓多少成员（候选池） |
| `--dry-run` | 关 | 只抓 + 打印候选，不邀请 |
| `--no-join` | 关 | 不自动加入源群 |
| `--max-per-day` | 45 | 每日成功上限（按状态文件当天 `ok` 数） |
| `--min-delay` / `--max-delay` | 45 / 120 | 每用户后随机睡眠秒数 |
| `--state` | `logs/invite_state.jsonl` | 状态文件（去重 + 日上限依据） |
| `--data-dir` / `--members` | `data` / 自动 | 成员 CSV 目录 / 指定路径 |
| `--queue` | — | 队列文件（队列模式） |
| `--watch` / `--interval` | 关 / 30 | 常驻：空闲时每 `interval` 秒重读队列 |
| `--once` | 关 | 队列模式处理完第一个 pending 即退出 |
| `--list-queue` | — | 只列队列，不连 Telegram |
| `--results` / `--report-dir` | `tasks/results.jsonl` / `logs/pull_reports` | 结果与报告落盘位置 |

### 5.6 `tg_pull_bot.py` 命令与参数

| 命令 | 作用 |
| --- | --- |
| `/pull <源群> <目标群> [limit=30] [dryrun]` | 入队；源支持 `@name` / `t.me/name` / `t.me/+hash` / `t.me/joinchat/xxx`，目标只接受 `@name` |
| `/queue` | 队列（最近 20 条） |
| `/status` | 各状态计数 + 最近一条结果；pending 积压时提示检查执行端是否在跑 |
| `/results [n]` | 最近 n 条结果（默认 5，最多 20） |
| `/cancel <task_id>` | 取消 pending/running 任务（原子写回队列文件） |
| `/help`（`/start`） | 帮助 |

`/pull` 内置校验：源==目标拒绝、相同 `source+target` 已有 pending 拒绝重复入队、limit 必须 1–200、非法标识拒绝；`source` 规范化（`joinchat/xxx`、`+xxx` → `t.me/+hash`，`name` / `t.me/name` → `@name`）。

| 参数 / 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `--token` / `TG_BOT_TOKEN` | — | @BotFather 的 token |
| `--admins` / `TG_BOT_ADMIN_IDS` | — | 白名单，逗号分隔数字 user id（空则拒绝所有命令） |
| `--queue` / `--results` | `tasks/queue.jsonl` / `tasks/results.jsonl` | 与执行端同一路径 |
| `--offset` | `tasks/bot_offset.txt` | update offset 持久化 |
| `--poll-timeout` | 25 | getUpdates 长轮询秒数 |
| `--once` | 关 | 只拉一轮 update 就退出（调试） |
| `--selftest` | — | 离线自测命令解析 / 入队 / 取消，不连网 |

### 5.7 限速、去重与异常重试策略（汇总）

| 维度 | 策略 | 落点 |
| --- | --- | --- |
| 抓取限速 | 每群 `--group-delay`、每页 `--page 200`（`tg_member_tool.py scrape`）；`iter_participants` 遇 FloodWait 自动等 `seconds+5` 重试 | `tg_member_tool.iter_participants_retry` |
| 邀请限速 | 每用户后随机 sleep `min-delay~max-delay`（默认 45–120s） | `invite_candidates` |
| 每日配额 | `--max-per-day 45`，按 `logs/invite_state.jsonl` 当天 `ok` 计数，到上限停止 | `invite_candidates` |
| 去重① | 成员 CSV 按 `user_id` 去重（append 不重复抓） | `scrape_source` + `load_seen_ids` |
| 去重② | 邀请前跳过状态文件中已 `ok` 的 `user_id`（跨任务、跨来源生效） | `load_state` |
| 去重③ | Bot `/pull` 拒绝相同 source+target 的 pending 重复入队 | `handle_command` |
| `FloodWaitError` | `sleep(seconds+5)` 后继续（当前用户不记 ok，下次可重试） | `invite_candidates` |
| `PeerFloodError` | 账号被限流：**中止本次任务**，该 session 休息 1–3 天 | `invite_candidates` |
| 权限错误 | `ChatAdminRequiredError` / `ChatWriteForbiddenError` → 中止任务 | `invite_candidates` / `prepare_target` |
| 隐私 / 不可达 | `UserPrivacyRestrictedError`→`privacy`、`UserNotMutualContactError`→`not_mutual`、`UserChannelsTooMuchError`→`too_much`、`UserKickedError`→`kicked`、`UserDeactivatedError`→`deactivated`、`UserAlreadyParticipantError`→`already`，逐条写入状态文件后继续下一个 | `invite_candidates` |
| 队列竞态 | worker 每次 `update_task` 先重读队列再写回；每轮处理前重读 pending，Bot 随时可追加 | `update_task` / `pick_pending` |
| Bot 轮询 | `getUpdates` 失败 sleep 5s 重试；401（token 错）/ 409（webhook 或另一个进程占用）直接退出提示 | `poll_loop` |
| Bot 消息 | 单条回复截断 3900 字符；单条命令异常不影响轮询 | `poll_loop` |

### 5.8 验证记录（离线，不连 Telegram）

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 语法 | `python -X utf8 -m py_compile scripts\tg_pull_workflow.py scripts\tg_pull_bot.py` | 通过 |
| 工作流 CLI | `python -X utf8 scripts\tg_pull_workflow.py --help` | 通过（含 `--watch` / `--interval` / `--once` / `--list-queue`） |
| 队列空读 | `python -X utf8 scripts\tg_pull_workflow.py --list-queue` | `队列共 0 条，pending 0 条` |
| 队列单测 | `python -X utf8 tests\test_queue_unit.py` | `UNIT_OK`：make_task / save_queue / load_queue / update_task / pick_pending / 坏行跳过 / safe_name |
| Bot 自测 | `python -X utf8 scripts\tg_pull_bot.py --selftest` | `SELFTEST_OK`：白名单、help、空队列、入队、重复拒绝、源==目标、非法 limit、目标为邀请链接、`/pull@bot` 后缀、joinchat 规范化、queue/status/results/cancel、未知命令 |
| 跨模块联调 | `python -X utf8 tests\test_integration_bot_workflow.py` | `INTEGRATION_OK`：bot 入队 → workflow 读 pending → update_task 改状态 + append_result → bot `/status` `/results` 回显 → `/cancel` 后 workflow 不再视为 pending |

真实环境需要用户填入 `TELEGRAM_API_ID/HASH`（+首次交互式验证码登录出 session）、`TG_BOT_TOKEN`、`TG_BOT_ADMIN_IDS` 后才能连 Telegram；脚本无凭据时优雅退出并给出提示。

### 5.9 风险与边界

- 批量把陌生人拉进群属于 Telegram ToS 明确禁止的 spam 行为，账号可能被限流（`PeerFlood`）或封禁；**只用自己管理的群、只邀请同意的人**。
- 抓成员只能抓「userbot 账号已加入」的群；对隐藏成员列表的群、无权限的频道抓不全（`iter_participants_retry` 已吞掉 `ChatAdminRequiredError`/`ChannelPrivateError` 并跳过）。
- 邀请成功与否很大程度取决于对方隐私设置（`UserPrivacyRestrictedError` 常态化），失败率通常高于成功率，属正常现象。
- `/cancel` 只改队列标记：若 worker 已在执行该任务，已发出的邀请不可撤回。

---

## 6. 证据（样例）

高置信博彩群（`data/tg_gamble_groups.csv` 前几条，`confidence=high`）：

| username | 链接 | 上下文摘要 |
| --- | --- | --- |
| a131104 | https://t.me/a131104 | 菲律宾灰产菠菜棋牌彩票 13.9K人 |
| AG13888 | https://t.me/AG13888 | 极速赛车、加拿大28、时时彩开庄程序红包牛牛 |
| bcdlzs | https://t.me/bcdlzs | 博彩行业代理招商群（刷水/套利）9.8K人 |
| bcshequ | https://t.me/bcshequ | 全球博彩社区 dongsen.cc（彩票博彩、体育、电竞、棋牌、真人、老虎机） |
| betasia88 | https://t.me/betasia88 | 博彩行业新闻推送 40.6K人 |
| amjwg | https://t.me/amjwg | 支付通道 三方四方 BC QP 彩票 专业讨论 18.8K人 |
| ATKFGZS188 | https://t.me/ATKFGZS188 | 阿天卡发工作室【六合,彩票,棋牌,博彩】24.2K人 |
| bwjl51 | https://t.me/bwjl51 | 东南亚包网交流群（建站/支付/菠菜/API） |
| xy80net | https://t.me/xy80net | 信游娱乐：博彩、棋牌、真人、体育、电竞、老虎机、捕鱼 |
| dongnanyahangyejiaoliu | https://t.me/dongnanyahangyejiaoliu | 菲律宾/柬埔寨/缅甸 BC交流群 6.9K人 |

博彩推广仓库样例（`data/repo_desc_contacts.csv`）：

| 仓库 | 域名 | 描述摘要 |
| --- | --- | --- |
| Yiyi369813/- 等 6 个 | xs10510.com | 新盛娱乐 缅甸实体赌场 在线开户 |
| zdn200dali/-、clylpt/- | 376838.com | 创联娱乐 / 创联沙巴体育 博彩平台 |
| xinshengjiancheng-pixel/* | xs9216.com、xs8133.com、js8824.vip | 新盛娱乐 入口/备用网址 |
| ytungs477-sudo/* | 211671.com、sts805.com | 华纳国际圣淘沙 注册入口 / 综合盘 |
| tonglongke/- | 05311.cc | 腾龙国际娱乐 百家乐/牛牛/龙虎 |
| QQ1326874092/- | 979997.tv、xsj115.cc | 百家乐网址 / PG电子网址 |
| we45698uiyturdtfy/tops-12683434 | macau778.com | 皇冠博彩网址 |

---

## 7. 影响

- GitHub 已经成为中文 Telegram 博彩流量的「公开索引层」：导航站 README / HTML 直接把数万条 `t.me` 链接与分类摊开；推广侧用 0★ SEO spam 仓库 + 描述堆域名的方式做搜索占位，同一入口域名会挂在多个马甲仓库下，删一个还有备份。监测这类仓库比盯单个站点更省力。
- 对「拉人」需求：开源工具能用，但在 Telegram 现行风控下成功率取决于**目标群管理权限 + 对方隐私设置**，不是工具问题；大批量强拉会被 `PeerFlood` 限流。

---

## 8. 建议（实操注意）

1. **合规边界**：把陌生人拉群/私信属于 Telegram ToS 明确禁止的 spam 行为，账号随时可能被限或封；只用自己有权管理的群、只邀请明确同意的人。
2. 抓群成员前先 `resolve` 看 `megagroup` / `participants_count`；对 `ChannelPrivateError` / `ChatAdminRequiredError` 的群直接跳过（脚本已处理）。
3. 邀请先 `--dry-run` 看总数；正式跑时用 `--limit` 小步试（先 5–10 个），确认没有 `no_admin` 再放大。
4. 多账号必须各用各的 session（`--sessions s1,s2,s3`），任一撞 `PeerFlood` 脚本会自动停用该 session。
5. 数据更新：导航站仓库每天在更新，重新跑 `tools/github_repo_search.py` + `tools/extract_tg_links.py` 即可滚动刷新；定期复核 `tg_gamble_groups.csv` 中失效的群（脚本 `resolve` 可批量测活）。

---

## 9. 复测方法

```powershell
# 1) 重新检索 GitHub（断点续跑，已完成的 query 自动跳过）
python tools\github_repo_search.py --queries tools\queries_gamble.txt --out .slb-scratch\gh_repos.json

# 2) 浅克隆导航仓库（→ .slb-scratch/repos/）
python tools\clone_repos.py

# 3) 抽链接（全量 + 上下文 + 分节）
python tools\extract_tg_links.py
python tools\extract_gamble_sections.py
python tools\build_gamble_dataset.py      # 生成 data/tg_gamble_groups.csv
python tools\merge_datasets.py             # 生成 data/github_repos_all.csv + data/gamble_domains.csv

# 4) 工具脚本检查
python -m py_compile scripts\tg_member_tool.py
python scripts\tg_member_tool.py --help
```

---

## 10. 附录

### 10.1 时间线

| 时间 | 动作 |
| --- | --- |
| 20:00–20:04 | 第 1 批 GitHub 检索（42 关键词）→ 428 仓库 |
| 20:05–20:09 | 第 2 批检索（34 关键词）→ +214 仓库（去重 627） |
| 20:09–20:10 | 浅克隆 18 个导航仓库（~245MB） |
| 20:10–20:16 | 抽 t.me 链接：18,675 唯一 username；博彩上下文 417 → 强词 245 → 分节合并 5,157 |
| 20:16–20:19 | 生成域名清单（217）、仓库描述联系人（27）、拉人 bot 项目清单（48） |
| 20:19–20:22 | 写 `scripts/tg_member_tool.py`，py_compile + merge/stats 功能测试通过 |
| 第 2 轮 | 写 `scripts/tg_pull_workflow.py`（抓→校验→限速邀请的队列工作流）、`scripts/tg_pull_bot.py`（Bot 控制端）；队列/命令解析/跨模块离线单测通过；README 追加第 5 章 |
| 第 3 轮 | 导出群组链接汇总（`data/tg_gamble_group_links*.*`、`data/links_by_cat/` 6 类）+ `tools/export_group_links.py`；清理 `__pycache__` 与一次性脚本，测试脚本迁入 `tests/` |

### 10.2 关键文件

- `data/tg_gamble_groups.csv` — 5,157 条博彩 Telegram 群组/频道（主交付）
- `data/github_repos_all.csv` — 627 个仓库
- `data/gamble_domains.csv` — 217 个域名（含噪声）
- `data/repo_desc_contacts.csv` — 27 条推广仓库 → 域名/t.me
- `data/tg_member_bot_projects.csv` — 48 个拉人 bot 项目
- `scripts/tg_member_tool.py` — Telethon 抓成员/邀请入群工具
- `scripts/tg_pull_workflow.py` — 自动拉人工作流执行端（userbot：源群抓成员 → 目标群邀请；单次 / 队列 / `--watch` 常驻）
- `scripts/tg_pull_bot.py` — Bot 控制端（`/pull` 入队、`/queue`、`/status`、`/results`、`/cancel`；白名单管理员；`--selftest`）
- `tasks/queue.jsonl`、`tasks/results.jsonl` — 运行时队列与结果（首次 `--watch` 或 Bot 入队后生成）
- `tools/` — 采集脚本（github_repo_search / extract_tg_links / extract_gamble_sections / build_gamble_dataset / merge_datasets / queries_gamble.txt）
- `tools/clone_repos.py` — 批量浅克隆 19 个导航仓库到 `.slb-scratch/repos/`
- `tools/export_group_links.py` — 群组链接汇总导出（生成 `data/tg_gamble_group_links*.*` 与 `data/links_by_cat/`）
- `data/tg_gamble_group_links.txt` / `.csv` / `_high.txt`、`data/links_by_cat/*.txt` — 从主表导出的链接汇总（5,157 条 / high 245 条 / 6 个分类）
- `docs/PROJECT_GOAL_AND_PROMPT.md` — v1.0 项目目标书 + 开发提示词
- `tests/` — 离线测试（`python -X utf8 tests\test_queue_unit.py`、`tests\test_integration_bot_workflow.py`）
- `.slb-scratch/` — 临时目录（72h 自动清理，现仅剩占位文件）：克隆仓库、检索 JSON 等中间产物按第 9 节命令重跑生成
