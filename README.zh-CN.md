# Palimpsest · 叠简

[English](./README.md) | **简体中文**

> **让长篇小说在跨章、跨会话、跨模型之后，仍然是同一本可审计的书。**

[![Python Version](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache--2.0-green.svg)](./LICENSE)
[![CI](https://github.com/lxinfei5/palimpsest/actions/workflows/ci.yml/badge.svg)](https://github.com/lxinfei5/palimpsest/actions/workflows/ci.yml)

---

## 🖥️ 本地可视化工作台 (Web Workbench)

安装后运行 `palimpsest gui`（或 `palimpsest serve`），无需前端构建步骤，直接在浏览器体验全功能小说工程工作台（默认监听 `http://127.0.0.1:8765/`）：

> 💡 **工作台特性**：
> - 📖 **正文分册阅读**：原作 (`original`) / 续写 (`continue`) / 改写 (`rewrite`) 物理分卷隔离，夜间 / 日间 / 古籍羊皮纸 (Parchment) 沉浸排版。
> - 👥 **正典百科与证据链**：S/A/B 角色卡与**原文精确短引（Evidence quote & ref）**。
> - 🧭 **状态与伏笔监控**：角色此刻动态状态矩阵 (`character_states`) 与未收束伏笔追踪 (`open_threads`)。
> - 🛡️ **一键门禁审计**：在线运行 `Quality` 续写门禁、`Check` 静态防人名漂移与证据链核验、`Validate` 目录合规校验。
> - ⚡ **上下文装配与导出**：滑块动态设定字符预算装配 Prompt，一键下载 EPUB 与 SillyTavern 酒馆世界书。

---

## 📖 什么是 Palimpsest？

**Palimpsest（重写本 / 叠简）** 指古代羊皮纸上擦拭后重新书写、但底层墨迹依然可辨的重写文本。

在 AI 辅助长篇创作的世界里，我们缺少的从来不是“写出下一段话”的模型能力，而是**在关闭聊天窗口之后依然留存的那本书**。

### 问题空间的勘测（Why Palimpsest?）

长篇小说在引入 AI 创作时，往往会在写到数万字后陷入失控，其根本原因在于传统工具忽视了**“书本身是一个需要工程化管理的数据对象”**：

1. **上下文遗忘与漂移**：聊天记忆随着会话结束而清空，换个模型或跨过几十万字后，AI 开始胡乱捏造设定。
2. **正典（Canon）与状态（Continuity）混杂**：历史已确立的事实与“此刻这一章的状态”搅在一起，写完新章节后无人回写状态，导致下一章对着过期的旧卡生成。
3. **原作被覆盖与黑盒锁定**：续写和改写直接覆写原稿，无法追溯；商业写作软件将设定锁在私有云数据库中，无法 Git 协作，无法本地 Diff，换工具即作废。
4. **一键生成器的虚假繁荣**：一口气连写百章的脚本无法保证长篇前后的逻辑一致性与人物弧光。

### 我们的第一性原理

> **书是一份耐久、可版本化、带证据链的数据对象，而不是一次性的聊天记录或封闭的 SaaS 数据库。**

Palimpsest 把长篇小说当成一个 **Git 仓库** 来管理，并为 **Coding Agent**（如 Claude Code、Cursor、Codex、Windsurf 等）提供一套确定性的操作契约：

- 📁 **一书一文件夹**：每本书独立存放在 `books/<book-id>/`（`00`–`09` 目录），文件夹是**唯一真相源**。
- 🧊 **正典冻结，状态可变，原作不覆盖**：关键设定强制携带原文证据短摘录（Evidence）；此刻状态动态追踪；续写与改写分册独立落盘。
- 🛡️ **确定性归代码，创造力归模型**：原稿摄取、背景考据检索归档、格式校验与质量门禁由本地 Python CLI 严格把控，不浪费模型算力；文本理解、世界观抽取与正文创作由 Agent 执行。
- 🔒 **防正文注入与一书一沙箱**：外部原文与检索资料均为不可信材料（L0/L1），正文与网页摘录中的提示词注入会被代码层与规约严格隔离；多书之间默认绝对隔离。

---

## 🗂️ 单本书的标准结构（00–09 规范）

在 `books/<book-id>/` 目录下，所有数据被清晰地解耦为 10 个层级：

```text
books/<book-id>/
├── 00_meta/          # 书目元数据（book.yaml）
├── 01_sources/       # 原文与背景资料（raw 只读原稿 / normalized 标准分章 / chunks 检索切片 / research L0 考据归档）
├── 02_canon/         # 正典设定（人物/地理/势力/规则/时间线，带原文证据）
├── 03_continuity/    # 动态状态（人物当前状态/未解伏笔 open_threads/冲突记录）
├── 04_outline/       # 纲要与任务书（分卷大纲、continue_brief、rewrite_brief）
├── 05_manuscript/    # 正文手稿（original 原作 / volumes 分卷续写与改写）
├── 06_prompts/       # 本书专属 Prompt 与文风约定（system.md）
├── 07_export/        # 衍生导出物（分卷 EPUB、SillyTavern 世界书等）
├── 08_sessions/      # Agent 会话审计日志（Input / Actions / Open questions）
├── 09_reviews/       # 审校与质量清单（quality_checklist.md）
└── _agent/           # Agent 当前焦点与状态锁（STATE.md）
```

---

## 🚀 快速上手（Quick Start）

### 1. 环境准备与安装

需要 Python 3.10+ 环境：

```bash
# 克隆仓库
git clone https://github.com/lxinfei5/palimpsest.git
cd palimpsest

# 创建虚拟环境并安装核心依赖
python3 -m venv .venv
source .venv/bin/activate  # Windows 用户使用 .venv\Scripts\activate
pip install -e ".[dev]"
```

### 2. 体验内置样例书《港铃》

项目中自带了一本完整的短篇小说样例 [`books/harbor-bell`](./books/harbor-bell)（CC0 许可，包含三章原作 + 一章续写及完整正典）：

```bash
# 查看当前所有书目
palimpsest list

# 检查书籍目录结构与 Schema 合规性
palimpsest validate harbor-bell

# 运行续写质量门禁检查（检查章节元数据、字数偏离度与 session 记录）
palimpsest quality harbor-bell

# 运行一致性静态检查（检测正典证据链、实体提及与伏笔状态）
palimpsest check harbor-bell

# 为特定章节按优先级装配上下文
palimpsest context harbor-bell --chapter c004 --max-chars 4000

# 启动本地可视化工作台（Web GUI，自动打开浏览器）
palimpsest gui
# 或使用阅读服务：palimpsest serve
# 浏览器访问 http://127.0.0.1:8765/
```

### 3. 创建、应用预设、入库、AI 自动抽取与角色试戏

```bash
# 1. 初始化原创书，或基于内置可组合预设一步开同人/试戏书（不靠零散主观习惯）
palimpsest preset list
palimpsest new my-book --title "我的第一本小说"
palimpsest new my-au --title "港铃：海关书吏 AU" \
  --preset fanwork,dialogue \
  --extends harbor-bell \
  --fandom "港铃" \
  --au-premise "沈晚潮第二年秋调任海关书吏而非留守灯塔"

# 2. 用确定性 CLI 清洗规范化本地原稿（自动拷贝至 raw、分章规范化、初始化 original，永不覆盖已有原稿）
palimpsest ingest my-book /path/to/your/raw.txt

# 3. 可选：使用 Exa 检索背景考据资料并无覆写归档至 01_sources/research/（L0 不可信外部数据）
EXA_API_KEY=... palimpsest research my-book "19世纪沿海灯塔雾钟"

# 4. AI 自动抽取闭环：打包防注入原文+Schema 喂给模型，再用确定性 CLI 审校落盘（不静默覆写已有正典）
palimpsest extract pack my-book --target characters --from original
palimpsest extract apply my-book bundle.yaml --dry-run
palimpsest extract apply my-book bundle.yaml

# 5. 可审计角色对话 / 试戏沙盘 + SillyTavern 单角色扮演卡导出
palimpsest dialogue init my-au --characters shen-wanchao,gu-qingtong --scene "起雾前十分钟在底楼对质旧账本"
palimpsest dialogue pack my-au --id d001
palimpsest export st my-au --all-characters
```

### 4. 唤起 Coding Agent 协作

在你的 Agent 界面（如 Claude Code / Cursor / Codex / Windsurf）中，直接向 Agent 发送指令：

```text
请阅读 AGENTS.md，对 books/my-book 执行 parse-characters 与 parse-world，并运行 palimpsest validate my-book --sync-index 与 palimpsest check my-book。
```

Agent 会自动按照 [AGENTS.md](./AGENTS.md) 的任务契约抽取 S/A/B 级角色卡（附带原文证据引用）、梳理势力与世界观规则，并生成会话日志。

---

## 🔍 背景考据检索（`palimpsest research`）

世界观设定与历史/行业考据需要可追溯来源。`palimpsest research` 基于 Python 标准库直接调用 [Exa](https://exa.ai/) (`POST https://api.exa.ai/search`)，按单书沙箱归档检索结果：

- **标准单 Key 配置**：仅读取环境变量 `EXA_API_KEY`（测试环境可设 `EXA_BASE_URL`），零额外第三方重依赖。
- **无覆写 L0 归档**：以 `01_sources/research/YYYYMMDD-HHMMSS-<slug>.md` 落盘，重名自动递增后缀绝不覆盖旧笔记；记录 `query`、`provider: exa`、`retrieved_at`、`url`/`title`/`publishedDate`/`highlights`/`text` 及 `sha256` 校验摘要。
- **防注入围栏**：全部笔记标记 `trust_level: L0`、`inert_data: true`，清洗 `<script>`/`<style>` 并使用动态波浪号围栏包裹外部文本。
- **门禁与上下文闭环**：`palimpsest validate` 校验笔记元信息与摘要；`palimpsest check` 支持正典卡通过 `ref: "research/<note-id>"` 引用并核验摘录；`palimpsest context --include-research` 按最低优先级 P7 可选装配。

---

## 🛠️ 开发者指南（Developer Guide）

如果你希望为 Palimpsest 贡献代码、扩展命令或对接自定义工作流，请参考以下指引。

### 1. 架构核心与模块分工

代码仓库位于 [`src/palimpsest/`](./src/palimpsest/)，核心逻辑分为以下几层：

| 模块 | 核心职责 |
|---|---|
| [`cli.py`](./src/palimpsest/cli.py) | 基于 Python 标准库 `argparse` 的命令行入口，显式注册全部内置子命令。 |
| [`books.py`](./src/palimpsest/books.py) & [`paths.py`](./src/palimpsest/paths.py) | 书籍沙箱创建/发现、严格 `book-id` 路径安全校验与模板实例化。 |
| [`presets.py`](./src/palimpsest/presets.py) | 内置可组合预设（`original` / `fanwork` / `dialogue`）、非破坏性叠加与上游只读引用配置。 |
| [`chapters.py`](./src/palimpsest/chapters.py) & [`volumes.py`](./src/palimpsest/volumes.py) | 统一的 front matter 解析、章节 ID 归一化（`c`/`r`/`s`/`d`）、分册与版本化原稿（`original/vNNN_...`）发现。 |
| [`canon.py`](./src/palimpsest/canon.py) | `02_canon/` 单一真源读取、显式 `canon_refs` 上游只读借用、`divergence.yaml` 加载、`_index.yaml` 单向同步与分册作用域 `03_continuity/`。 |
| [`dialogue.py`](./src/palimpsest/dialogue.py) | 可审计角色对话 / 试戏沙盘（`05_manuscript/volumes/dialogue/`）脚手架、列表与对戏上下文打包。 |
| [`extract.py`](./src/palimpsest/extract.py) | AI 自动抽取确定性闭环：防注入 `extract pack` 备料与原子校验/冲突保护 `extract apply`（冻结正典修改自动路由至 `09_reviews/canon_change_requests.md`）。 |
| [`ingest.py`](./src/palimpsest/ingest.py) | 确定性本地文本摄取（多编码清洗、自动分章、防覆写初始化原稿与元数据回写）。 |
| [`research.py`](./src/palimpsest/research.py) | 纯标准库 Exa `/search` 背景检索客户端、L0 不可信数据清洗、SHA-256 摘要与无覆写归档。 |
| [`validate.py`](./src/palimpsest/validate.py) | 目录结构、YAML 语法、角色卡与 `_index.yaml` 一致性、分册元数据与研究笔记静态校验。 |
| [`quality.py`](./src/palimpsest/quality.py) | 续写/改写交付门禁（按分册/章定位、严格区分 `source_after` / `source`、支持按章归档 brief 与会话日志核查）。 |
| [`check.py`](./src/palimpsest/check.py) | 一致性扫描：正典与研究证据链原文命中核验、降噪人名漂移检测、伏笔滑窗追踪与状态过期预警。 |
| [`context.py`](./src/palimpsest/context.py) | 分级上下文装配（精准匹配任务 brief、全类正典与时间线、可选 P7 研究笔记、整块裁剪绝不腰斩 YAML）。 |
| [`export/`](./src/palimpsest/export/) | 衍生导出适配器（`epub.py` 打包标准电子书，`st.py` 编译 SillyTavern 世界书与写作卡，均支持纯内存生成）。 |
| [`reader/`](./src/palimpsest/reader/) | 基于标准库 `ThreadingHTTPServer` 的本地 Web 工作台与只读 API（支持 `--read-only` / `PALIMPSEST_READ_ONLY=1`）。 |

### 2. 运行自动化测试

项目使用 `pytest` 编写了完整的单元测试与集成测试（HTTP 检索测试采用本地 Mock Server，无外部网络依赖）：

```bash
# 运行全部测试
pytest -v

# 运行特定模块测试
pytest tests/test_research.py -v
```

### 3. 核心扩展点

- **添加自定义校验规则**：可在 [`src/palimpsest/check.py`](./src/palimpsest/check.py) 中增加新的文本一致性静态分析逻辑（如时间线跳跃检测、阵营冲突检测）。
- **新增导出格式**：在 [`src/palimpsest/export/`](./src/palimpsest/export/) 下实现新的导出生成器，并在 [`export/__init__.py`](./src/palimpsest/export/__init__.py) 中注册。
- **自定义 Schema**：在 [`schemas/`](./schemas/) 目录下维护各实体的 YAML Schema，修改后更新 `validate.py`。

---

## 🌐 自托管只读部署指南（以 Nginx + Docker 为例）

Palimpsest Web 工作台采用零额外外部重型依赖设计，后端仅依赖 Python 3.10+ 标准库与 `pyyaml`，可快速安全部署为只读在线演示站点。

### 1. 安全基线原则

- 🔒 **永远只监听本地回环**：`palimpsest serve` 默认仅监听 `127.0.0.1:8765`，**绝不可直接暴露原生 HTTP 端口到公网**。
- 🔐 **公网必须开启只读模式**：对外演示时务必启用 `--read-only`（或设置环境变量 `PALIMPSEST_READ_ONLY=1`），并在反向代理层禁用 `POST` 等写方法，配合容器只读挂载（`./books:/app/books:ro`）。EPUB / SillyTavern 下载在只读模式下通过纯内存生成提供，不写盘。
- 🛡️ **反向代理与 HTTPS**：前端由 Nginx / Caddy 进行反向代理并启用 TLS。
- 👤 **最小权限运行**：使用非 root 专用用户（如 `palimpsest` 或容器隔离环境）运行应用。

### 2. 方式 A：Docker Compose 一键部署（推荐）

仓库已内置生产就绪的 [`Dockerfile`](./Dockerfile) 与 [`docker-compose.yml`](./docker-compose.yml)（默认开启 `PALIMPSEST_READ_ONLY=1` 与 `:ro` 只读挂载）：

```bash
git clone https://github.com/lxinfei5/palimpsest.git
cd palimpsest
docker compose up -d
```

### 3. 方式 B：Linux 原生 Systemd + Nginx 反向代理

参考模板 [`deploy/palimpsest.service`](./deploy/palimpsest.service) 与 [`deploy/nginx.conf.example`](./deploy/nginx.conf.example)（替换 `your-domain.example` 为你的域名后重载 Nginx）。

---

## ⚖️ 生态位与能力对照

| 维度 | Palimpsest 叠简 | Sudowrite / Novelcrafter | 开源一键生成器 | SillyTavern 酒馆 |
|---|:---:|:---:|:---:|:---:|
| **数据归属** | ✅ 本地文件，可 Git、可 Diff | ❌ 锁在厂商云端数据库 | ⚠️ 散落在脚本输出目录 | ⚠️ 浏览器 IndexedDB / 散落文件 |
| **正典与状态隔离** | ✅ 物理分家，关键设定带证据 | ⚠️ 部分支持（易过期） | ❌ 无分层，越写越漂 | ❌ 聊天与设定杂糅 |
| **原作保护** | ✅ 原作冻结，续写/改写另册 | ❌ 直接覆盖原稿 | ❌ 一次性输出 | — |
| **跨模型与 Agent** | ✅ 规约通用，随时换模型/Agent | ❌ 绑定厂商界面与订阅 | ⚠️ 通常绑定特定 API | ❌ 换会话即丢失上下文 |
| **确定性质量门禁** | ✅ 本地代码检查，不耗 Token | ❌ 无 | ❌ 无 | ❌ 无 |
| **目标场景** | 严肃长篇、长线版本化创作 | 商业网文辅助当场润色 | 批量洗稿/粗制烂造 | 角色扮演与聊天互动 |

---

## 📚 延伸阅读与文档矩阵

- 🎯 **[docs/00-purpose.md](./docs/00-purpose.md)**：深入探讨为什么“书是数据对象”的第一性原理与拒绝清单。
- 📜 **[AGENTS.md](./AGENTS.md)**：面向 Coding Agent 的最高行动规约与任务契约。
- ⚡ **[GETTING_STARTED.md](./GETTING_STARTED.md)**：30 秒简明命令速查表。
- 💬 **[PHRASES.md](./PHRASES.md)**：与 Agent 协作时的高效提示词模版。

---

## 📄 许可证 (License)

- 本仓库核心代码采用 **[Apache-2.0](./LICENSE)** 许可证开源。
- 样例书《港铃》（[`books/harbor-bell`](./books/harbor-bell)）采用 **[CC0-1.0](./books/harbor-bell/LICENSE)**（公有领域贡献）。
