# CHANGELOG · 文心（ENG-27）

## [Round 7 · R7-W1 至 R7-W4 · 2026-12-01] 真·诗云引擎 v1.0（五层句/联云拼装、局部精英演化与按需双模式共创）

### Added & Verified
- **R7-W1（`poetry-cloud/cloud_miner.py`，19/19 PASS）**：L0 种子锚定蓝图（五绝/七绝/五律/七律/22 词牌/歌行，支持 `USER_SEED` `exact`/`adaptable` 与韵部自动推断）+ L1 三源 0-Token 素材云召回（300 万分句逐字原引 `VERBATIM_CORPUS` + `round4/mining/query.py` `STATISTICAL_HINT` + `route_gate v2` 知识卡）。
- **R7-W2A（`poetry-cloud/cloud_assembler.py`，12/12 PASS）**：L2 0-Token 句/联级组合大浪淘沙与多路线拼装（支持 `slot_candidates`/`couplet_candidates`、四态溯源标签、`check.py + lint.py` + 禁字禁词 + 时空连贯硬筛，输出 Top-3 互异轨迹与逐句位 `slot_drawers`）。
- **R7-W2B（`poetry-cloud/cloud_evolve.py` + `cli.py cloud`，12/12 PASS；`test_cloud_*.py` 43/43 PASS，`Contracts` 14/14 PASS）**：L3 局部弱句引爆与 `elite_guard` 精英保留演化（严禁篡改 `exact` 用户种子，零退化并写 `lineage.py` 谱系）+ L4 真人一键换句（`swap_slot`）与四段式 Markdown「诗云共创卡片」渲染（`render_cloud_card`），统一入口 `poetry-cloud/cli.py cloud {mine,assemble,burst-prepare,burst-finalize,swap,render}`。
- **R7-W3（`experiments/round7_cloud_eval/`，双臂 12/12 硬校验 PASS）**：在全新 `Holdout-Cloud-6`（种子起/末句续写、五律多联拼装、60 字《临江仙》、真原句半集句、旧稿局部颈联迭代）上完成 `Cloud_v1` 全链端到端实跑（L3 精英守卫晋升 4/6、稳守 2/6）与跨模型双盲对照（Gemini + DeepSeek 12 票）：合并 **`Cloud_v1` 6/12（50.0%）vs 第六轮冠军 `B_gated` 6/12（50.0%）**，彻底消除第五轮同窗多稿稀释断崖（21.9%→50.0%），并在**五律联对拼装（`C703`）**与**旧稿局部颈联迭代（`C706`）**上 **2–0 全票胜出**；同步产出 6 张人机共创卡片集 `human_cloud_showcase.md` 并定位 v1.1 改进点（长调词按片/句组拼装 + 中等级重字惩罚）。
- **R7-W4（`.agents/skills/compose-wenxin/`）**：保持 `SKILL.md` **51 行极简**与「按需选用」跨模型黄金规范，接入 Mode 1（轻量单遍）+ Mode 2（真·诗云深度共创）双模式按需指引并更新 `references/tools.md`。

## [Round 6 · R6-W1 至 R6-W4 · 2026-12-01] 重字体检、门控 v2、集句 v0.4、跨作者模型实证与便携技能包自包含

### Added & Upgraded
- **R6-W1A（`form/lint.py`，`form/` 26/26 PASS）**：新增只读确定性重字与中二联/合掌体检模块与 CLI（`LINT_ADVISORY`），自动豁免叠词与词牌必叠句。
- **R6-W1B（`poetics/route_gate.py` v2，44/44 PASS）**：新增集句/纯核查 `TOOL_REDIRECT` 前置分流、15 卡 `register_guard` 语体护栏、多信号现代情境桥接及独立便携包路径自适配。
- **R6-W2A（`poetry-cloud/cento_search.py` v0.4，26/26 PASS）**：新增基于 537 意象/14 语义大类的主题域与末句连贯防线及 Top-8 互异候选输出。
- **R6-W3（`experiments/round6_eval/`，30/30 硬校验 PASS）**：在全新 `Holdout-6B` 上完成 DeepSeek 三臂 18 场（`B_v2_lint` 15/24 = 62.5% 第一，8–4 胜基线 A、4–2 胜物理隔离双路 `C4_isolated`）与 Gemini 跨作者双臂 6 场（`A_gemini` 12–0 胜强制流程版 `B_v2_gemini`，Kappa 1.0），确立「工具严格按需选用、绝不强制前置」的跨模型原则，正式定论单遍 `B-Gated + lint` 为最优主架构。
- **R6-W4（`integrations/build_skill.py` & `.agents/skills/compose-wenxin/`，14/14 PASS）**：将 `route_gate.py`、`P13–P20` 与 `form/lint.py` 纳入 29 文件随包镜像，保持 `SKILL.md` 50 行极简并通过独立目录冷启离线验收（全栈 176/176 PASS）。

## [Round 5 · Waves 1–4 · 2026-12-01] L1–L5 全栈升级、Holdout-8 跨模型双盲实证与 Top-1 门控晋升

### Upgraded & Added
- **Wave 1 · L1 形式底座（`form/`，10/10 PASS）**：`form/check.py` 新增只读繁简/异体查韵回退（`variant_lookups`，零篡改原文）；`form/patterns.json` 扩充 16 个高频宋词权威正体谱式至 22 种；通过 `integrations/build_skill.py` 同步进 `.agents/skills/compose-wenxin/references/form/`。
- **Wave 1 · L2 全库挖掘活检索（`round4/mining/query.py`，31/31 PASS）**：新增 `cliche`/`author`/`pivot`/`imagery` 4 个只读亚秒级 CLI 子命令（`STATISTICAL_HINT` 口径）。
- **Wave 2 · L3 Top-1 门控路由（`poetics/route_gate.py`，27/27 PASS）**：统一 49 条索引（含 `P13`–`P20`），精准触发单卡或静默 `NO_CARD_NEEDED`。
- **Wave 2 · L4 诗云引擎 v0.3 + C3 锦标赛（`poetry-cloud/`，23/23 PASS）**：支持全部 22 词牌、集句 `--exclude-title` 与时空/季节冲突过滤、炼字 `--mining-hint`，以及实验性 `tournament.py` 精英保留匿名锦标赛。
- **Wave 3 · L5 `Holdout-8` 跨模型双盲评测（`experiments/round5_eval/`，35/35 PASS）**：A/B-Gated/C3 三臂 24/24 硬校验通过；Gemini + DeepSeek 跨模型 24 场（48 票，一致率 79.2%，Kappa 0.583）实证 **`B-Gated` 总胜率 78.1%（25/32），对冻结基线 A 10–6（62.5%，8/8 全一致）**，C3 6–10（37.5%，未达晋升门槛）。产出 `results_holdout8.md` 与 4 题匿名真人盲选包 `human_blind_pack.md`。
- **Wave 4 · 条件化晋升（`integrations/`，14/14 PASS）**：仅将实证胜出的 Top-1 门控指引（1 句）与升级后 `form/` 镜像晋升入 `.agents/skills/compose-wenxin/`，全栈 140/140 测试通过；C3 保持实验性可选状态。

## [Round 4 · Batch 2 · 2026-11-30] 诗云 v0.2 靶向升级 & 全 12 题 36 场盲评收官

### Upgraded
- `poetry-cloud/` v0.2（`common.py`、`lianzi.py`、`cento_search.py`、`cli.py`、`test_poetry_cloud.py`、`README.md`、`demo_outputs.json`）：
  - 扩充 556 组繁简/异体字查询映射 + 两级上下文退避，解决现代简体草稿炼字命空问题；
  - 新增 `--max-char-repeat`（默认 1）跨句重字硬约束与词牌叠句豁免，默认五绝集句跨句重字降至 0；
  - 回归与集成测试扩至 **17/17 通过**。

### Added
- `experiments/round4_eval/` 下半场 6 题（`OE04/05/06/07/11/12`）完整三组实验档案：`cond_a_part2.json`、`cond_b_part2.json`、`cond_c2_turn1.json`、`cond_c2_turn2_critique.json`、`cond_c2_evolution.json`、`r4_part2_lineage.jsonl`（26 节点）、`blind_p2_ab/`、`blind_p2_ac/`、`blind_p2_bc/`、`aggregate_12tasks.py` 及全 12 题总实证报告 `results_12tasks.md`。

## [Round 4 · Batch 1 · 2026-11-30] 全库挖掘、诗云 MVP、P13–P20 与上半场盲评

### Added
- `round4/mining/`：332,867 篇全量唐宋语料挖掘引擎（537 意象 / 19,490 共现 / 92 新颖搭配 / 2,400 表达候选 / 50 名家指纹，20.011 秒，13/13 测试通过）。
- `poetry-cloud/` MVP（PC01–PC04，11/11 初始测试通过）。
- `round4/studies/`：新增双篇对读 `P13–P20`、4 篇全库专题研究、Notion 分层混合架构方案；`manifests/round4-pairs-manifest.json`。
- `experiments/round4_eval/`：12 题开放基准与上半场 6 题 18 场盲评。

### Preserved
- 第三轮冻结基线（commit `4f6fc40`：`corpus/`、`concordance/`、`form/`、`poetics/`、`.agents/skills/compose-wenxin/`、`integrations/`）全程零破坏性修改。
