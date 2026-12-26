# 对 Agent 怎么说（复制即用）

工作区根目录：本仓库。先读 `AGENTS.md`（宗旨与铁则）和 `docs/00-purpose.md`。

---

## 新建 + 解析

```text
工作区：Palimpsest 仓库根目录
请严格按 AGENTS.md 执行。

1. palimpsest new <id> --title "<书名>"
2. 将原文从 <本地路径> 执行 ingest
3. parse-characters + parse-world
4. 输出 S/A 角色总表，并列出待我确认的低置信项
```

## 只解析角色

```text
解析 books/<id> 的角色。
按 schemas/character.schema.yaml。
S/A 独立 yaml，C 进 _extras，更新 _index 与 relationships。
```

## 续写一章

```text
续写 books/<id>。
先读 continue_brief（没有就根据我说的写一份），
再写 05_manuscript/volumes/continue/ 下一章。
遵守 canon 与 continuity，写完更新 character_states 与 open_threads。
```

## 改写指定章

```text
按 books/<id>/04_outline/rewrite_brief.md 改写。
产出到 05_manuscript/volumes/rewrite/，不要覆盖 original。
```

## 质量 / 上下文 / 一致性 / 导出

```text
对 books/<id> 跑 palimpsest quality 与 palimpsest check，列出 warning 再决定是否续写。
需要生成时先 palimpsest context books/<id> --chapter <cXXX>。
导出：palimpsest export st <id>；分册 epub 用 palimpsest export epub <id> --volume continue。
```

## 同人 / AU 开书（只读借用原作正典）

```text
请按 AGENTS.md §5.7 执行：
1. palimpsest new <fic-id> --title "<同人标题>" --preset fanwork,dialogue --extends <upstream-book-id> --fandom "<原作名>" --au-premise "<AU 一句话前提>"
2. 补齐 02_canon/divergence.yaml 的 overrides 与 preserved_rules
3. 跑 palimpsest validate <fic-id> && palimpsest check <fic-id>
```

## 角色对话 / 试戏沙盘

```text
请按 AGENTS.md §5.8 在 books/<id> 发起一场试戏：
1. palimpsest dialogue init <id> --characters <slug1,slug2> --scene "<场景前提>"
2. palimpsest dialogue pack <id> --id d001 读取上下文
3. 严格贴合各角色 speech_style 与 voice_samples 写完对白，落盘在 d001，不改写 02_canon
4. 跑 palimpsest quality <id> --volume dialogue --chapter d001
```

## AI 自动抽取（原文 / 考据 / 对戏 → 结构化正典）

```text
请按 AGENTS.md §5.9 执行自动抽取：
1. 运行 palimpsest extract pack <id> --target <characters|world|voice|divergence|continuity|all> --from <auto|original|dialogue|research>
2. 严格按包内 Output Schema 生成候选 YAML（附逐字 evidence.quote）并保存为临时 bundle.yaml
3. 运行 palimpsest extract apply <id> bundle.yaml --dry-run 检查无误后落盘，再跑 palimpsest validate <id> && palimpsest check <id>
4. 向我汇报新建卡、追加语料，以及路由到 09_reviews/canon_change_requests.md 的冻结正典变更提案
```

## 对照（只读）

```text
对照 books/<id-a> 与 books/<id-b>，只读不写。
```
