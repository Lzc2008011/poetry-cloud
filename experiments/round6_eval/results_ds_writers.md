# 文心第六轮 · Holdout-6B 跨模型双盲评测报告

- 基准: `wenxin-holdout6b-r6-v1` | 随机种子: `2026120188` | 总场次: **18**
- 评委: claude-cli-deepseek-v4.1-flash-max, antigravity-gemini

## 1. 硬约束校验

| 条件 | 执行器 | 通过 | 通过率 |
|---|---|---|---|
| A_frozen_r3 | claude-cli / workbuddy/deepseek-v4.1-flash (effort=max) | 6/6 | 100.0% |
| B_gated_v2_lint | claude-cli / workbuddy/deepseek-v4.1-flash (effort=max) | 6/6 | 100.0% |
| C4_isolated_2branch | claude-cli / workbuddy/deepseek-v4.1-flash (effort=max) | 6/6 | 100.0% |

## 2. 各臂胜率

| 臂 | claude-cli-deepseek-v4.1-flash-max | antigravity-gemini | 合并 |
|---|---|---|---|
| **A_r3** | 3/12 (25.0%) | 4/12 (33.3%) | **7/24 (29.2%)** |
| **B_v2_lint** | 6.5/12 (54.2%) | 8.5/12 (70.8%) | **15/24 (62.5%)** |
| **C4_isolated** | 8.5/12 (70.8%) | 5.5/12 (45.8%) | **14/24 (58.3%)** |

## 3. 两两交手战绩（合并）

| 对阵 | 战绩 |
|---|---|
| `A_r3_vs_B_v2_lint` | A_r3 4 – B_v2_lint 8 |
| `A_r3_vs_C4_isolated` | A_r3 3 – C4_isolated 9 |
| `B_v2_lint_vs_C4_isolated` | B_v2_lint 4 – C4_isolated 2 – Tie 6 |

## 4. 跨模型评委一致率

- Raw Agreement: **61.1%** (11/18)
- Cohen's Kappa: **0.408**

## 5. 逐场明细

| 场次 | 题目 | 对阵 | claude-cli-deepseek-v4.1-flash-max | antigravity-gemini | 一致 |
|---|---|---|---|---|---|
| M01 | H6B01 | A_r3_vs_B_v2_lint | B_v2_lint | B_v2_lint | ✓ |
| M02 | H6B02 | A_r3_vs_B_v2_lint | B_v2_lint | B_v2_lint | ✓ |
| M03 | H6B03 | A_r3_vs_B_v2_lint | B_v2_lint | B_v2_lint | ✓ |
| M04 | H6B04 | A_r3_vs_B_v2_lint | A_r3 | B_v2_lint | ✗ |
| M05 | H6B05 | A_r3_vs_B_v2_lint | B_v2_lint | A_r3 | ✗ |
| M06 | H6B06 | A_r3_vs_B_v2_lint | A_r3 | A_r3 | ✓ |
| M07 | H6B01 | A_r3_vs_C4_isolated | A_r3 | C4_isolated | ✗ |
| M08 | H6B02 | A_r3_vs_C4_isolated | C4_isolated | C4_isolated | ✓ |
| M09 | H6B03 | A_r3_vs_C4_isolated | C4_isolated | C4_isolated | ✓ |
| M10 | H6B04 | A_r3_vs_C4_isolated | C4_isolated | C4_isolated | ✓ |
| M11 | H6B05 | A_r3_vs_C4_isolated | C4_isolated | A_r3 | ✗ |
| M12 | H6B06 | A_r3_vs_C4_isolated | C4_isolated | A_r3 | ✗ |
| M13 | H6B01 | B_v2_lint_vs_C4_isolated | B_v2_lint | B_v2_lint | ✓ |
| M14 | H6B02 | B_v2_lint_vs_C4_isolated | Tie | Tie | ✓ |
| M15 | H6B03 | B_v2_lint_vs_C4_isolated | Tie | Tie | ✓ |
| M16 | H6B04 | B_v2_lint_vs_C4_isolated | C4_isolated | B_v2_lint | ✗ |
| M17 | H6B05 | B_v2_lint_vs_C4_isolated | Tie | Tie | ✓ |
| M18 | H6B06 | B_v2_lint_vs_C4_isolated | C4_isolated | B_v2_lint | ✗ |
