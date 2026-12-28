# Telegram 自动化流量生成工作站 · 项目目标书 & 开发提示词

## 一、项目目标（v1.0）

**名称**：Telegram Automated Traffic Generation Workstation v1.0（本地 Web 控制台 + SQLite 数据中心）

**一句话目标**：把当前仓库的「3 个独立脚本 + 5 份 CSV + 7 个采集工具」整合成一个本地运行、浏览器可操作的一体化工作站——SQLite 数据中心 + FastAPI 控制台 + 队列调度器，执行面继续沿用现有 userbot 工作流（`scripts/tg_pull_workflow.py`），clone 后 `pip install -r requirements.txt && python run.py` 即可在 `http://127.0.0.1:8000` 完成「查群 → 入队 → 抓成员 → 拉人 → 看结果」全流程。

**成功标准（v1.0 验收，全部可命令复现）**

1. `python run.py --import` 把 5 份 CSV 导入 `data/workstation.db`：`groups=5157`、`repos=627`、`domains=217` 等。
2. `python run.py` 一条命令起 Web（127.0.0.1:8000）+ 可选 `--with-worker` 拉起 `tg_pull_workflow.py --queue tasks/queue.jsonl --watch`。
3. 看板「群组库」支持关键词（FTS5）+ 分类 + 置信度筛选，`/api/groups/stats` 与 README 4.2 分类计数一致。
4. 看板「任务队列」提交任务 → `tasks/queue.jsonl` 出现 pending → `tg_pull_workflow.py --list-queue` 可见 → 取消生效；校验规则与 Bot `handle_command` 完全同源（`normalize_source` / `normalize_target` / 重复 pending 拒绝 / limit 1–200）。
5. 「执行结果」页展示 `tasks/results.jsonl` 的 ok/fail/skip 与 reasons 分布；顶部统计卡显示今日成功数与剩余配额（45 − today_ok）。
6. `python -m pytest -q` 全绿（DB 导入 + API 入队/取消 + 校验拒绝用例），测试不连 Telegram、不需要凭据。
7. `git status` 不出现 `data/*.db`、`tasks/`、`logs/`、`*.session*`、`__pycache__`（.gitignore 已覆盖）。

**范围边界（v1.0 不做）**：不做登录/多租户/云部署（仅 127.0.0.1）；不重写 Telethon 逻辑、不改现有 3 个脚本的 CLI 行为；不做群发私信；不引入 ORM、前端构建链或任何 CDN 外链资源。

---

## 二、项目描述提示词（整段复制给 AI 编码工具）

```text
你是本仓库的主开发工程师。仓库：Telegram-Automated-Traffic-Generation-Workstation（Windows 10 + Python 3.13，命令统一用 `python -X utf8 ...`）。

## 1. 先读这些文件（不要重写，复用为主）

- README.md（重点第 4.5 章 Telegram 约束、第 5 章 自动拉人工作流：架构/参数表/限速去重策略）
- scripts/tg_member_tool.py
  可复用：load_api / make_client / resolve_peer / iter_participants_retry / load_state / append_state / invite_user / read_csv_rows
- scripts/tg_pull_workflow.py
  队列：make_task / load_queue / save_queue / update_task / append_result / pick_pending
  执行：run_task / run_queue；CLI：--queue tasks/queue.jsonl [--watch --interval 30 | --once | --list-queue]
- scripts/tg_pull_bot.py
  可复用：normalize_source / normalize_target / handle_command / poll_loop / selftest
- tools/：github_repo_search.py → clone_repos.py → extract_tg_links.py / extract_gamble_sections.py → build_gamble_dataset.py / merge_datasets.py
- data/*.csv：tg_gamble_groups.csv（5,157 行；列：username,url,cats,confidence,context,source）、github_repos_all.csv（627）、gamble_domains.csv（217）、repo_desc_contacts.csv（27）、tg_member_bot_projects.csv（48）

硬性约束：
- 现有 3 个脚本的 CLI 参数与输出格式保持不变；`python scripts\tg_pull_bot.py --selftest` 必须仍输出 SELFTEST_OK；`python scripts\tg_pull_workflow.py --help` 参数不变。
- 不把 token / api_hash / session 文件 / tasks/ / logs/ / data/members_*.csv 写进 git。
- 新增依赖仅允许 fastapi、uvicorn（dev：pytest、httpx）；不用 ORM，不用前端构建工具，页面不引 CDN（离线可用）。
- 所有校验/去重规则必须复用 tg_pull_bot 的 normalize_source / normalize_target 与重复 pending 判断，禁止再写第二套规则。

## 2. 目标（v1.0 交付物）

把「查群 → 入队 → 抓成员 → 拉人 → 看结果」收进一个本地 Web 控制台，执行面仍是 scripts/tg_pull_workflow.py（userbot）。Web 与 Bot 共用同一份 tasks/queue.jsonl 与 tasks/results.jsonl。

### 2.1 目录结构（必须按此创建，已有路径不得改）

app/
  __init__.py
  config.py          # 路径常量：DB=data/workstation.db；QUEUE=tasks/queue.jsonl；RESULTS=tasks/results.jsonl；STATE=logs/invite_state.jsonl
  db.py              # SQLite 建表 + CSV 导入（幂等 upsert）+ FTS5 查询；支持 python -m app.db --import
  api.py             # FastAPI 路由（见 2.3）
  refresh.py         # 采集刷新 + 日报生成（见 2.6）
  static/index.html  # 单页看板（原生 HTML/CSS/JS，无 CDN）
run.py               # 一键启动（见 2.5）
tests/
  test_db.py
  test_api.py
requirements.txt     # 追加 fastapi、uvicorn

### 2.2 SQLite 数据模型（app/db.py）

库文件 data/workstation.db（写进 .gitignore：data/*.db）。

groups(username TEXT PRIMARY KEY, url TEXT, cats TEXT, confidence TEXT, context TEXT, source TEXT,
       status TEXT DEFAULT 'unknown', members_count INTEGER, checked_at TEXT, first_seen TEXT)
groups_fts：FTS5 虚表(username, context, cats)，bootstrap 时重建；查询无命中回退 LIKE
repos(full_name TEXT PRIMARY KEY, html_url TEXT, stars INTEGER, forks INTEGER, language TEXT, updated_at TEXT, created_at TEXT, description TEXT)
domains(domain TEXT PRIMARY KEY, hits INTEGER, source TEXT)
bot_projects(full_name TEXT PRIMARY KEY, stars INTEGER, language TEXT, note TEXT)   # 列名以 CSV 实际表头为准

接口函数：bootstrap(force=False) 幂等导入；search_groups(q=None, cat=None, confidence=None, status=None, limit=50, offset=0) -> (total, rows)；group_stats() -> {total, by_cat, by_confidence, by_status}。

### 2.3 Web API（app/api.py，加载 app/static/index.html 到 GET /）

GET  /api/health                      -> {ok:true, db, queue, results}
GET  /api/groups?q=&cat=&confidence=&status=&limit=50&offset=0  -> {total, items}
GET  /api/groups/stats                -> {total, by_cat, by_confidence, by_status}
POST /api/tasks  body {source,target,limit=30,dry_run=false}
     -> 复用 normalize_source / normalize_target / 重复 pending 校验 → append tasks/queue.jsonl（字段与 tg_pull_workflow.make_task 完全一致：id,source,target,limit,dry_run,status,created_by,created_at,error）
     -> 200 {ok:true, task}；非法/重复 -> 400 {ok:false, error}
GET  /api/tasks?status=&limit=100     -> 读 tasks/queue.jsonl，最新在前
POST /api/tasks/{id}/cancel           -> 仅 pending/running 可取消，改 status=cancelled（用 update_task 写回）
GET  /api/results?limit=20            -> 读 tasks/results.jsonl，最新在前
GET  /api/stats                       -> {queue:{pending,running,done,failed,cancelled}, today_ok, quota_left, top_reasons:[[reason,count],...]}
     today_ok 用 tg_member_tool.load_state(logs/invite_state.jsonl)；quota_left = 45 - today_ok

注：测试时 queue/results/state 路径需可注入（环境变量 TG_WORKSTATION_QUEUE / TG_WORKSTATION_RESULTS / TG_WORKSTATION_STATE 覆盖 config 默认值）。

### 2.4 单页看板（app/static/index.html，中文界面）

- 顶部 4 个统计卡：群组总数 / 今日成功 ok / 队列 pending / 今日剩余配额
- Tab1 群组库：搜索框（回车查 /api/groups?q=）、分类下拉（综合博彩/棋牌/彩票/体育/真人·电子/其他）、置信度筛选、表格（username 链到 https://t.me/{username}、cats、confidence、status、context 截断 80 字）、分页
- Tab2 任务队列：入队表单（源群、目标群、limit 默认 30、dryrun 勾选）+ 提交；队列表格（id、status、source→target、limit、dry_run、created_at、取消按钮）；每 6 秒自动刷新
- Tab3 执行结果：最近 20 条结果 + reasons 条形图（纯 CSS 宽度百分比）
- Tab4 状态：/api/health + /api/stats + 一行提示「执行端：python scripts\tg_pull_workflow.py --queue tasks\queue.jsonl --watch」
- 禁止任何外链资源；所有数据走 /api/*

### 2.5 一键启动（run.py）

python run.py                 # 自动 bootstrap 后起 uvicorn 127.0.0.1:8000（打印看板地址）
python run.py --with-worker   # 额外子进程：python scripts\tg_pull_workflow.py --queue tasks\queue.jsonl --watch --interval 10（无 TELEGRAM_API_ID/HASH 时打印提示，只起 Web，不崩）
python run.py --import        # 只导入 CSV 后退出，打印 groups=/repos=/domains= 计数
python run.py --port 8080

### 2.6 采集刷新（app/refresh.py）

python -m app.refresh [--with-clone]
  依次子进程执行：tools/github_repo_search.py → tools/extract_tg_links.py → tools/extract_gamble_sections.py → tools/build_gamble_dataset.py → tools/merge_datasets.py → bootstrap() 重新导入
  对比导入前后 groups：新增 username 列表、总数、分类统计 → 写 reports/YYYY-MM-DD.md
  失败记 reports/refresh.log，不影响 Web 服务。clone_repos.py 只在 --with-clone 时执行。

### 2.7 测试（tests/，pytest）

test_db.py：临时 DB 导入 data/tg_gamble_groups.csv → 断言行数 5157、search_groups(q="彩票") 非空、group_stats()["total"]==5157。
test_api.py（fastapi.testclient.TestClient + 临时 queue/results/state，环境变量注入）：
  POST /api/tasks 合法 → 200 且 queue.jsonl 多一条 pending；
  源==目标 → 400；重复 pending → 400；limit=999 → 400；
  GET /api/tasks 可见；POST /api/tasks/{id}/cancel → cancelled；
  GET /api/groups?q=博彩 → 200 且 total>0。
测试不得连 Telegram、不得依赖真实凭据。

## 3. 验收标准（逐条自证，贴实际输出）

1. pip install -r requirements.txt 后 `python run.py --import` 输出 groups=5157 repos=627 domains=217
2. python run.py 能起，http://127.0.0.1:8000 返回看板，/api/health ok
3. /api/groups?q=彩票 有结果；/api/groups/stats 与 README 4.2 分类计数对齐
4. 看板提交一条 dry_run 任务 → tasks/queue.jsonl 出现 pending → `python scripts\tg_pull_workflow.py --list-queue` 可见 → 取消生效
5. `python scripts\tg_pull_bot.py --selftest` 仍 SELFTEST_OK；`python scripts\tg_pull_workflow.py --help` 参数不变
6. `python -m pytest -q` 全绿
7. git status 不含 data/*.db、tasks/、logs/、*.session*、__pycache__

## 4. 里程碑（一个里程碑一个 commit，中文 conventional commits）

M1  app/db.py + bootstrap + --import + tests/test_db.py
M2  app/api.py 只读接口（groups/search/stats/health）+ static 页面骨架
M3  任务接口（POST/GET /api/tasks、cancel、results、stats）+ tests/test_api.py
M4  run.py（--with-worker / --import / --port）+ .gitignore 补 data/*.db + README 追加「第 11 章 工作站使用说明」
M5  app/refresh.py + reports/YYYY-MM-DD.md 日报

## 5. 每次回复的输出要求

- 改了哪些文件（列表）
- 新增依赖
- 实际运行的验证命令 + 关键输出
- 未完成项 / 已知问题（没有就写「无」）
```
