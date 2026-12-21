# 文心第七轮 · Holdout-Cloud-6 真诗云引擎 vs 单遍冠军 双盲评测报告

- 基准: `wenxin-cloud6-r7-v1` | 种子: `202612017` | 场次: **6**
- 评委: antigravity-gemini-4-neon-blind-judge, deepseek-v4.1-flash-blind-judge

## 1. 硬约束与重字体检

| 条件 | 执行器 | 硬校验 | 平均 lint 提示 |
|---|---|---|---|
| B_gated_v2_lint_r6_champ | claude-cli / workbuddy/deepseek-v4.1-flash (effort=max) | 6/6 | 0.00 |
| Cloud_v1 | claude-cli / workbuddy/deepseek-v4.1-flash (effort=max) + poetry-cloud v1.0 | 6/6 | 0.17 |

## 2. 各臂胜率

| 臂 | antigravity-gemini-4-neon-blind-judge | deepseek-v4.1-flash-blind-judge | 合并 |
|---|---|---|---|
| **B_gated** | 4/6 (66.7%) | 2/6 (33.3%) | **6/12 (50.0%)** |
| **Cloud_v1** | 2/6 (33.3%) | 4/6 (66.7%) | **6/12 (50.0%)** |

## 3. 跨模型评委一致率

- Raw Agreement: **66.7%** (4/6) | Cohen's Kappa: **0.333**

## 4. 逐题明细

| 场次 | 题目 | antigravity-gemini-4-neon-blind-judge | deepseek-v4.1-flash-blind-judge | 一致 |
|---|---|---|---|---|
| M01 | C701 | B_gated | Cloud_v1 | ✗ |
| M02 | C702 | B_gated | B_gated | ✓ |
| M03 | C703 | Cloud_v1 | Cloud_v1 | ✓ |
| M04 | C704 | B_gated | B_gated | ✓ |
| M05 | C705 | B_gated | Cloud_v1 | ✗ |
| M06 | C706 | Cloud_v1 | Cloud_v1 | ✓ |
