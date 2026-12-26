# 30 秒上手

先读根目录 [`README.md`](./README.md) 的宗旨与架构铁则（推理：[docs/00-purpose.md](./docs/00-purpose.md)）。下面只讲怎么跑。

```bash
cd palimpsest
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# 看样例书
.venv/bin/palimpsest list
.venv/bin/palimpsest validate harbor-bell
.venv/bin/palimpsest quality harbor-bell
.venv/bin/palimpsest check harbor-bell
.venv/bin/palimpsest context harbor-bell --volume continue --chapter c004 --max-chars 8000
.venv/bin/palimpsest export st harbor-bell
.venv/bin/palimpsest export epub harbor-bell --volume original

# 本地可视化工作台（gui 为 serve --open 的快捷别名）
.venv/bin/palimpsest gui
# 只读演示模式：.venv/bin/palimpsest serve --read-only
# 打开 http://127.0.0.1:8765/
```

样例书 `books/harbor-bell`（《港铃》）是原创短篇（CC0）：三章原作 + 一章续写，canon / continuity 已填好。

## 新建并入库自己的书

```bash
# 1. 创建书沙箱
.venv/bin/palimpsest new my-xianxia --title "我的仙侠"

# 2. 用确定性 CLI 摄取本地原稿（清洗编码、自动分章、安全初始化 original，不覆盖已有原稿）
.venv/bin/palimpsest ingest my-xianxia /path/to/raw.txt

# 3. 可选：按书沙箱归档背景考据资料（需设置 EXA_API_KEY，L0 不可信数据无覆写落盘至 01_sources/research/）
EXA_API_KEY=... .venv/bin/palimpsest research my-xianxia "19th century maritime fog bells"
```

然后对 Coding Agent 说（见 `PHRASES.md`）：

```text
解析 books/my-xianxia，按 AGENTS.md 执行 parse-characters + parse-world，并跑 palimpsest validate my-xianxia --sync-index 与 palimpsest check my-xianxia。
```

## 目录流水线

| 路径 | 含义 |
|------|------|
| `00_meta/` | 书目元数据 |
| `01_sources/` | 原文与背景资料（raw 只读 / normalized 规范分章 / chunks 检索切片 / research L0 考据归档） |
| `02_canon/` | 正典设定（角色卡为唯一真源，`_index.yaml` 可用 `--sync-index` 派生刷新） |
| `03_continuity/` | 动态状态与伏笔（支持 `volumes/<vol>/` 分册作用域覆盖） |
| `04_outline/` | 大纲 / 任务书（支持 `briefs/<chapter>.md` 按章归档） |
| `05_manuscript/` | 正文；原作在 `original/`（版本化不覆盖），续写/改写在 `volumes/` |
| `06_prompts/` | 本书提示词 |
| `07_export/` | 可选导出（EPUB / SillyTavern） |
| `08_sessions/` | Agent 日志 |
| `09_reviews/` | 审校 |

更完整的边界见 `docs/03-direction-a.md`。
