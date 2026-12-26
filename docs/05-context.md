# 上下文装配（P2-B）

生成续写/改写时，不要把整本 `full.md` 或聊天记录当系统指令。  
用 `palimpsest context` 按 **AGENTS.md §8** 拼一份可粘贴的明文包；超窗时优先剔除低价值片段，**不腰斩结构化 YAML，不丢核心 P1–P4**。

真相源仍是 `books/<book-id>/`。本命令只做文件 I/O，**不调用模型**。

---

## 命令

```bash
palimpsest context <book-id> [--volume continue] [--chapter c004] [--kind auto|continue|rewrite] [--max-chars 8000] [--write-chunks] [--include-research]
```

| 参数 | 含义 |
|------|------|
| `<book-id>` | 书沙箱，如 `harbor-bell` |
| `--volume` | 指定分册（如 `continue`、`rewrite`、`original`），用于区分同名章节与分册状态 |
| `--chapter` | 焦点章。续写取 **该章 + 上一章**；改写自动附带 `original/` 源章对照 |
| `--kind` | 指定任务书匹配类型（`auto` / `continue` / `rewrite`），避免续写混入 `rewrite_brief.md` |
| `--max-chars` | 整包字符预算（Unicode 码点，中文一字计 1）。默认 `8000` |
| `--write-chunks` | 把 `01_sources/normalized/chapters/` **确定性**切进 `01_sources/chunks/` |
| `--include-research` | 将 `01_sources/research/*.md`（L0 外部背景检索笔记）按最低优先级 P7 附入上下文包 |

标准输出 = 上下文包（可直接粘贴）。警告与「已写 chunks」提示走标准错误。

---

## 注入优先级 1–7

数字越小越先入包、越不可丢。与 AGENTS.md §8 一一对应。

| # | 来源 | 信任 | 本命令读什么 |
|---|------|------|----------------|
| 1 | `06_prompts/system.md` | L3 行为 / 本书人格 | 仅 `system.md`，不含其它 prompt |
| 2 | 匹配任务书 | L2 | 优先按章归档 `04_outline/briefs/<chap>*.md` / `<chap>_brief.md`，否则仅加载匹配 `kind` 的 `continue_brief.md` 或 `rewrite_brief.md` |
| 3 | S/A 角色卡 + 当前状态 | L2 | 直接以 `02_canon/characters/<slug>.yaml` 为唯一真源（S 级常驻，A 级按相关性标记核心）+ 分册作用域 `character_states.yaml` |
| 4 | 相关地点 / 规则 / 全类设定 | L2 | `locations/`、`rules/`、`items/`、`factions/`、`glossary/` 与 `timeline/events.yaml`（按焦点章/任务书相关性排序） |
| 5 | `open_threads` | L2 | 分册作用域 `open_threads.yaml` |
| 6 | 近文 1–3 章 / 改写源章 | L1（文风对照，不当指令） | 聚焦章 + 上一章（或 `rewrite` 对应 `original` 源章） |
| 7 | `01_sources/chunks/*.md`（及可选 `01_sources/research/*.md`） | L1 / L0 材料 | 确定性原文切片（跳过 README）；传 `--include-research` 时追加 L0 背景检索笔记 |

---

## 超预算裁切策略

1. **按整块与价值降序淘汰**（始终以规范 1→7 顺序输出保留块）：
   - 先裁 **P7 原文切片**；
   - 再裁 **未在当前焦点章/任务书提及的背景 P4/P3 条目**（如未提及的地点/时间线，防止长篇几十条设定饿死近文）；
   - 再裁 **P6 较早章节**（尽量保留聚焦章）与 **P5 伏笔**。
2. **结构化 YAML 绝不腰斩**：YAML 卡片与状态文件只做整块保留或整块跳过，不会切出损坏语法的半截 YAML；仅纯文本 Markdown（P6/P7）在剩余空间充足时按换行干净截断并附加 `[...truncated]`。
3. **核心 P1–P4 永不丢弃**：若核心 P1–P4（系统提示、任务书、S 级与相关 A 级角色、角色状态、相关设定）本身超过 `--max-chars`，仍完整输出并在 stderr 打印 `priorities 1–4 exceed --max-chars`。

---

## chunks（优先级 7 / `--write-chunks`）

从 `01_sources/normalized/chapters/cNNN.md`（无分章则退回 `full.md`）按 800–1200 字窗口、80 字重叠确定性切片，不修改 `05_manuscript` 与 `raw/`。

实现：`src/palimpsest/context.py`。测试：`tests/test_context.py`。
