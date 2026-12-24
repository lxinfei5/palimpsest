# 一致性检查（P2-D）

CLI：`palimpsest check <book-id> [--volume continue] [--thread-window 3]`

四条确定性审计规则，不调用模型。

| 规则 | 做什么 | 级别 |
|------|--------|------|
| `evidence` | 核验 `02_canon/` 角色与全部设定卡的 `evidence` 出处章节是否存在、`quote` 引文（支持 `……` / `...` 省略号拼接）是否真实按序命中原文；`voice_samples` 与无证据非推断卡给警告 | **error**（伪造/断裂证据） / warning（缺证据或语料漂移） |
| `name-drift` | 正文里像完整人名的词能否被 `02_canon`（或书级 `check.ignore_names`）解释 | **error** |
| `open-threads` | `must_keep_on_continue` 且 `status: open` 的线索，在最近 `--thread-window`（默认 3）章内是否点到非主角名关键词 | warning |
| `stale-states` | `character_states.yaml`（支持 `03_continuity/volumes/<vol>/` 覆盖）的 `as_of_chapter` 是否落后于扫描范围内最新章 | warning |

退出码：仅 warning → `0`；有 error → `1`。

## 1. 证据链核验（`evidence`）

- 扫描 `02_canon/characters/<slug>.yaml` 与 `locations/factions/items/rules/glossary` 全部设定卡。
- 每条 `evidence` 的 `ref`（如 `c001`、`c004`、`full.md`、`original/c002`）必须在手稿或 `01_sources/normalized/` 中存在，否则报 **error**。
- `quote` 去除空白差异并按省略号拆段后，必须按序命中对应章节原文，否则报 **error**，防止模型幻觉伪造证据。
- 若某张正典卡未标记 `inferred: true` 且 `evidence` 为空，发出 **warning**。

## 2. 人名漂移（`name-drift`）

1. 从 `02_canon/characters/`（含 `_extras.yaml`）与全部 5 类设定收集 `name` / `aliases` 作为白名单，并支持 `00_meta/book.yaml` 的 `check.ignore_names`（或 `03_continuity/check_ignore.yaml`）书级豁免。
2. 对常见非人名三字器物/植物/场所词与高频后缀进行降噪过滤（如「白玉兰」「青铜器」「明月光」「玻璃瓶」等不误报）。
3. 正文里冒出未入典的完整汉名（如「赵铁柱」「欧阳铁柱」）或拉丁全名（`First Last`）→ **error**。

## 3. 未收束线索（`open-threads`）

- 只检查 `must_keep_on_continue: true` 且仍 `open` 的条目（支持分册覆盖 `03_continuity/volumes/<vol>/open_threads.yaml`）。
- 优先使用条目的显式 `keywords`；自动提取关键词时**剔除角色名与别名**，避免「主角出场即假通过」。
- 采用最近 `--thread-window` 章滑窗（默认 `3`，单章严格检查可传 `--thread-window 1`），更贴合长篇多线交错推进的规律。

## 4. 过期状态（`stale-states`）

- 支持分册覆盖 `03_continuity/volumes/<vol>/character_states.yaml`，未建立时回退至默认 `03_continuity/character_states.yaml`。
- `as_of_chapter` 的排序键小于范围内最新 `cNNN` / `rNNN` / `sNNN` 时警告。
