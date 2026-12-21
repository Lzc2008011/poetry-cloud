# 文心第六轮 · Holdout-6B 跨模型双盲评测报告

- 基准: `wenxin-holdout6b-r6-v1` | 随机种子: `2026120199` | 总场次: **6**
- 评委: claude-cli-deepseek-v4.1-flash-max, antigravity-gemini

## 1. 硬约束校验

| 条件 | 执行器 | 通过 | 通过率 |
|---|---|---|---|
| A_frozen_r3_gemini | antigravity-subagent-gemini | 6/6 | 100.0% |
| B_gated_v2_lint_gemini | antigravity-subagent-gemini | 6/6 | 100.0% |

## 2. 各臂胜率

| 臂 | claude-cli-deepseek-v4.1-flash-max | antigravity-gemini | 合并 |
|---|---|---|---|
| **A_gemini** | 6/6 (100.0%) | 6/6 (100.0%) | **12/12 (100.0%)** |
| **B_v2_gemini** | 0/6 (0.0%) | 0/6 (0.0%) | **0/12 (0.0%)** |

## 3. 两两交手战绩（合并）

| 对阵 | 战绩 |
|---|---|
| `A_gemini_vs_B_v2_gemini` | A_gemini 12 |

## 4. 跨模型评委一致率

- Raw Agreement: **100.0%** (6/6)
- Cohen's Kappa: **1.0**

## 5. 逐场明细

| 场次 | 题目 | 对阵 | claude-cli-deepseek-v4.1-flash-max | antigravity-gemini | 一致 |
|---|---|---|---|---|---|
| M01 | H6B01 | A_gemini_vs_B_v2_gemini | A_gemini | A_gemini | ✓ |
| M02 | H6B02 | A_gemini_vs_B_v2_gemini | A_gemini | A_gemini | ✓ |
| M03 | H6B03 | A_gemini_vs_B_v2_gemini | A_gemini | A_gemini | ✓ |
| M04 | H6B04 | A_gemini_vs_B_v2_gemini | A_gemini | A_gemini | ✓ |
| M05 | H6B05 | A_gemini_vs_B_v2_gemini | A_gemini | A_gemini | ✓ |
| M06 | H6B06 | A_gemini_vs_B_v2_gemini | A_gemini | A_gemini | ✓ |
