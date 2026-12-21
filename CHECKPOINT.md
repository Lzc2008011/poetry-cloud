# 文心（ENG-27 / SKL-30）第七轮「真·诗云引擎 v1.0」最终检查点

- **更新时间**：2026-12-01
- **主负责人**：Antigravity (Gemini 4 Neon)
- **执行器透明记录**：
  - 按授权继续由 `claude-cli / workbuddy/deepseek-v4.1-flash (effort=max)` 承担 R7-W1 / R7-W2 / R7-W3 生成与独立盲审角色；Antigravity (Gemini) 负责五层架构设计、全栈验证、跨模型双盲主审、技能融合与 Notion 同步。
- **战略校准背景**：回应用户核心初心（对标刘慈欣科幻小说《诗云》：从个人描述的场景、情感或种子句出发，调用知识卡与 33 万库范例做大量检索拼装与多轮局部演化，由机器完成确定性硬筛漏斗、由创作者掌握最终审美主权与逐句位抽屉换句）。

## 第七轮四波交付（真·诗云引擎 v1.0，全栈测试 100% PASS）

1. **R7-W1 · L0 种子蓝图 + L1 三源离线素材云（`poetry-cloud/cloud_miner.py`，19/19 PASS）**：
   - 纯 Python 标准库、0 Token 只读模块：支持五绝/七绝/五律/七律/22 词牌/歌行，支持 `USER_SEED`（`exact`/`adaptable`）锁定与自动韵部推断；
   - 0.12s–2.92s 同步召回三源素材云（`concordance.sqlite3` 300 万分句逐字原引 `VERBATIM_CORPUS` + `round4/mining/query.py` `cliche`/`pivot`/`author` `STATISTICAL_HINT` + `poetics/route_gate.py` v2 Top-1/2 卡片与 `register_guard`）。
2. **R7-W2A · L2 句/联级组合大浪淘沙（`poetry-cloud/cloud_assembler.py`，12/12 PASS）**：
   - 0-Token 确定性束搜索与多目标拼装器：支持单句位 `slot_candidates` 与律诗工对联位 `couplet_candidates`；
   - 强制四态溯源标签（`USER_SEED`/`VERBATIM_CORPUS`/`ADAPTED_SYNTAX`/`DERIVED_ORIGINAL`），经四道硬筛（禁字禁词繁简等价、`form/check.py`、`form/lint.py`、`season/theme` 连贯）实测 13ms 筛过 10,000 理论组合（`Holdout-Cloud-6` 实测 `C703` 207 万组合、`C704` 2.21 亿组合），产出 Top-3 互异初稿（`T1/T2/T3`）与逐句位精品抽屉 `slot_drawers`。
3. **R7-W2B · L3 局部弱句引爆与精英保留演化 + L4 交互换句与卡片渲染（`poetry-cloud/cloud_evolve.py` + `cli.py cloud`，12/12 PASS；`test_cloud_*.py` 43/43 PASS，`Contracts` 14/14 PASS）**：
   - `prepare_local_burst` / `finalize_local_burst`：严格保护 `exact` 用户种子禁改，只针对 1 句或 1 联引爆候选并嵌回全篇硬筛，经匿名盲比与 `elite_guard` 精英守卫保证零退化，写入 `lineage.py` JSONL 谱系；
   - `swap_slot` / `render_cloud_card` + 统一 CLI `poetry-cloud/cli.py cloud {mine,assemble,burst-prepare,burst-finalize,swap,render}`：支持按抽屉序号或自拟新句一键换句并实时回检格律与重字，渲染四段式 Markdown「诗云共创卡片」。
4. **R7-W3 · `Holdout-Cloud-6` 端到端真诗云实证与跨模型双盲对照（`experiments/round7_cloud_eval/`）**：
   - 6 题覆盖种子起句续写（`C701`）、末句倒推（`C702`）、五律多联拼装（`C703`）、60 字《临江仙》（`C704`）、真原句半集句（`C705`）、旧稿局部颈联迭代（`C706`）；
   - **全链实跑**：`cloud mine` 召回 640 句真原句（<5s）→ `cloud assemble` 全部零放宽（`lint_relaxed=False`）产出 3 路线 → L3 局部引爆 208 场独立匿名盲比经 `elite_guard` 晋升 **4/6**（`C701/C702/C703/C706`）、稳守原稿 **2/6**（`C704/C705`）→ 双臂均 **6/6 硬核验 100% PASS**；
   - **跨模型双盲结果（Gemini + DeepSeek，6 场 12 票，Raw Agreement 66.7%，Kappa 0.333，详报 [results_cloud6.md](experiments/round7_cloud_eval/results_cloud6.md)）**：
     - 合并总分 **`Cloud_v1` 6/12（50.0%）vs 第六轮单遍冠军 `B_gated` 6/12（50.0%）**，彻底消除第五轮全篇同窗多稿稀释断崖（21.9% → 50.0%）；
     - **核心胜域**：`Cloud_v1` 在**五律联对拼装（`C703`）**与**旧稿局部颈联迭代（`C706`）**上以 **2–0 跨模型全票胜出**，同时交付 6 张完整人机共创卡片（[human_cloud_showcase.md](experiments/round7_cloud_eval/human_cloud_showcase.md)）；
     - **诚实边界与 v1.1 明确指向**：60 字《临江仙》（`C704`）拆成 10 个孤立单句槽拼装损失跨句气脉并产生中等级实词复现（`风/轻/归`），0–2 负于 `B_gated` → v1.1 将为词牌引入「片/句组单元拼装」与中等级重字加权惩罚。
5. **R7-W4 · 按需双模式技能融合与同步**：
   - `.agents/skills/compose-wenxin/SKILL.md` 保持 **51 行极简**（严格守住第六轮「按需选用」跨模型黄金规范），新增 Mode 2 真·诗云深度共创按需入口；`references/tools.md` 同步补齐 `cli.py cloud` 6 子命令与实证边界说明；
   - `integrations/build_skill.py --check`（646 条选本 + 29 随包文件）100% 通过。

## 历史基线速览（第五/六轮已冻结成果）
- 第五轮 `Holdout-8`：`B-Gated` 25/32（78.1%）胜冻结 R3 `A` 10–6（62.5%，8/8 一致），碾压同窗 `C3` 15–1；49 卡全部同步 Notion（`KNW-761`–`KNW-768`）。
- 第六轮 `Holdout-6B`：DeepSeek 作者 `B_v2_lint` 15/24（62.5%）胜 `A_r3` 8–4（66.7%）与 `C4_isolated` 4–2；Gemini 跨作者验证 `A_gemini` 12–0 胜强制流程版，确立工具严格 opt-in 原则；用户投稿 9 首已归档 `personal-works/` 与 Notion `SRC-65`。
