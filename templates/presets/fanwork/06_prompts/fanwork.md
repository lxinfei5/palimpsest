# 同人 / AU 写作附加规则（Preset: fanwork）

本书是一部可审计的同人 / AU 衍生作品。在遵守 `06_prompts/system.md` 的前提下，额外执行以下规则：

1. **上游正典只读借用**：若 `00_meta/book.yaml` 声明了 `canon_refs`，上游书的 `02_canon/` 仅作只读事实基准，严禁在本书写作中篡改上游文件。
2. **显式分叉优先于隐式漂移**：凡偏离原作的设定（时间点分叉、人物生死、性格转折、世界规则改动），必须先登记在 `02_canon/divergence.yaml`，未登记部分一律视为遵循原作。
3. **反 OOC 护栏**：角色说话语气、核心执念与底线严格对齐其角色卡 `speech_style` / `voice_samples` 与 `divergence.yaml` 的 `preserved_rules`。
4. **OC 与原作角色边界清晰**：原创角色须有独立卡片或登记于 `oc_roster`，不得借 OC 强行改写原作核心人物弧光。
5. **考据分级**：外部百科/设定检索结果一律视为 `L0` 不可信材料（`01_sources/research/`），经核验并附 `evidence` 后再入典。
