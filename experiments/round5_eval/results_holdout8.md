# 文心第五轮 · Holdout-8 双盲评测聚合报告

- 基准: `wenxin-holdout8-r5-v1`
- 随机种子: `20261201`
- 总场次: **24**
- 评委: **antigravity-gemini**, **claude-cli-deepseek-v4.1-flash-max**
- 臂标签: `A` = A_frozen_r3；`B-Gated` = B_gated_top1；`C3` = C3_elitist_tournament

## 1. 硬约束校验概览

| 条件 | 执行器 | 通过 | 通过率 | 未通过题目 |
|---|---|---|---|---|
| A_frozen_r3 | claude-cli / workbuddy/deepseek-v4.1-flash (effort=max) | 8/8 | 100.0% | — |
| B_gated_top1 | claude-cli / workbuddy/deepseek-v4.1-flash (effort=max) | 8/8 | 100.0% | — |
| C3_elitist_tournament | claude-cli / workbuddy/deepseek-v4.1-flash (effort=max) | 8/8 | 100.0% | — |

## 2. 各臂胜率（按评委分开及合并）

| 臂 | antigravity-gemini | claude-cli-deepseek-v4.1-flash-max | 合并 |
|---|---|---|---|
| **A** | 8/16 (50.0%) | 8/16 (50.0%) | 16/32 (50.0%) |
| **B-Gated** | 12/16 (75.0%) | 13/16 (81.2%) | 25/32 (78.1%) |
| **C3** | 4/16 (25.0%) | 3/16 (18.8%) | 7/32 (21.9%) |

## 3. 两两交手战绩

| 对阵 | antigravity-gemini | claude-cli-deepseek-v4.1-flash-max | 合并 |
|---|---|---|---|
| AB | A 3 – 5 B-Gated（平 0） | A 3 – 5 B-Gated（平 0） | A 6 – 10 B-Gated（平 0） |
| AC | A 5 – 3 C3（平 0） | A 5 – 3 C3（平 0） | A 10 – 6 C3（平 0） |
| BC | B-Gated 7 – 1 C3（平 0） | B-Gated 8 – 0 C3（平 0） | B-Gated 15 – 1 C3（平 0） |

## 4. 跨模型评委一致率

| 评委对 | 共同场次 | Raw Agreement | Cohen's Kappa |
|---|---|---|---|
| antigravity-gemini ↔ claude-cli-deepseek-v4.1-flash-max | 24 | 79.2% | 0.583 |

## 5. 逐题明细

| 场次 | 题目 | 对阵 | antigravity-gemini | claude-cli-deepseek-v4.1-flash-max | 一致 |
|---|---|---|---|---|---|
| M01 | HO01 | AB | B-Gated | B-Gated | ✓ |
| M02 | HO02 | AB | B-Gated | B-Gated | ✓ |
| M03 | HO03 | AB | B-Gated | B-Gated | ✓ |
| M04 | HO04 | AB | A | A | ✓ |
| M05 | HO05 | AB | B-Gated | B-Gated | ✓ |
| M06 | HO06 | AB | B-Gated | B-Gated | ✓ |
| M07 | HO07 | AB | A | A | ✓ |
| M08 | HO08 | AB | A | A | ✓ |
| M09 | HO01 | AC | A | C3 | ✗ |
| M10 | HO02 | AC | C3 | C3 | ✓ |
| M11 | HO03 | AC | A | C3 | ✗ |
| M12 | HO04 | AC | A | A | ✓ |
| M13 | HO05 | AC | C3 | A | ✗ |
| M14 | HO06 | AC | C3 | A | ✗ |
| M15 | HO07 | AC | A | A | ✓ |
| M16 | HO08 | AC | A | A | ✓ |
| M17 | HO01 | BC | B-Gated | B-Gated | ✓ |
| M18 | HO02 | BC | B-Gated | B-Gated | ✓ |
| M19 | HO03 | BC | B-Gated | B-Gated | ✓ |
| M20 | HO04 | BC | B-Gated | B-Gated | ✓ |
| M21 | HO05 | BC | B-Gated | B-Gated | ✓ |
| M22 | HO06 | BC | B-Gated | B-Gated | ✓ |
| M23 | HO07 | BC | B-Gated | B-Gated | ✓ |
| M24 | HO08 | BC | C3 | B-Gated | ✗ |

## 6. Wave 4 晋升门槛

- **B-Gated 胜 A**: 10/16 = 62.5% —— 门槛 >50%，达成 ✅
- **C3 胜 A**: 6/16 = 37.5% —— 门槛 ≥65%，未达成 ❌
- **结论**: 达到晋升门槛 🎉
