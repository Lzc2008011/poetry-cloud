# Poetry Cloud · 文心

面向古典诗词创作、校核与人机共创的**零外部依赖（纯 Python 3.10+ 标准库）**工程系统。

将 **33.2 万篇唐宋诗词与 300 万分句逐字索引**、**平水韵/词林正韵与 22 种权威词体确定性校验**、**49 张双篇诗学对读卡与 Top-1 门控路由**、**真·诗云（Poetry Cloud）v1.0 五层拼装与局部精英演化引擎**，以及可独立复制即用的便携 Skill **`compose-wenxin`** 整合在同一套离线可复现架构中。

---

## 核心能力与分层架构

| 模块 | 路径 | 说明 |
|---|---|---|
| **便携创作技能** | `.agents/skills/compose-wenxin/` | 自包含 29 个资料文件（含 646 条选本、10 组对读、宋词七家 28 首精读、49 卡门控路由与离线格律工具），复制目录即可在其他 Agent 客户端离线使用 |
| **确定性格律与重字体检** | `form/` | `check.py`（五绝/七绝/五律/七律各四式 + 22 种词体，含只读繁简/异体查韵回退 `variant_lookups`）与 `lint.py`（非叠字实词重字与中二联体检） |
| **诗学对读与 Top-1 门控** | `poetics/` | 49 条问题索引（含 `P13`–`P20`）、`route_gate.py` v2（静默 `NO_CARD_NEEDED` / 唯一 Top-1 `CARD_TRIGGERED` / `TOOL_REDIRECT` 集句查韵分流 + 语体护栏 `register_guard`） |
| **全库文学挖掘** | `round4/` | 基于 33.2 万唐宋诗词构建的 `wenxin_knowledge.sqlite3` 与 `imagery_lexicon.json`（537 意象、14 语义大类），提供亚秒级 `cliche` / `author` / `pivot` / `imagery` 统计提示 |
| **真·诗云引擎 v1.0** | `poetry-cloud/` | `cli.py cloud {mine,assemble,burst-prepare,burst-finalize,swap,render}`：种子蓝图 → 三源 0-Token 召回 → 句/联拼装与硬筛 → 局部弱句引爆与 `elite_guard` 精英保留 → 逐句位抽屉换句与共创卡片 |
| **公开语料与逐句索引** | `corpus/`、`concordance/`、`yuanqu/` | 对账 335 个分片、332,905 条来源记录（332,867 条不同录文）、3,009,573 条可检分句及元曲 11,057 条（大库默认不入 Git，可按脚本重建） |
| **跨模型双盲评测** | `experiments/` | 记录 Round 4–7 评测条件、脚本与匿名双盲报告 |

---

## 快速开始（免下载大库即可开箱使用）

环境要求：**Python 3.10+**，无需安装任何第三方包。

### 1. 使用便携技能 `compose-wenxin` 离线检索与取证

```powershell
python -X utf8 -B .agents/skills/compose-wenxin/scripts/find.py comparative wx-compare-01
python -X utf8 -B .agents/skills/compose-wenxin/scripts/find.py ci --author 姜夔
python -X utf8 -B .agents/skills/compose-wenxin/scripts/find.py route "同一个动作 前后换义" --limit 3
```

### 2. 确定性格律、韵书与重字校验

```powershell
python -X utf8 -B form/check.py book
python -X utf8 -B form/check.py lookup 平水韵 一行重
python -X utf8 -B form/check.py check 五绝 正文.txt
python -X utf8 -B form/check.py check 如梦令/后唐庄宗体 正文.txt --readings 读音.json
```

### 3. 重建完整大库（可选）

仓库未内置 `corpus/wenxin.sqlite3` 与 `concordance/concordance.sqlite3`。如需使用依赖 300 万分句索引的 `concordance` 查询或真·诗云全库集句/炼字召回，可从固定上游提交 `b8594f81a89752241442f2ce267d6f66f96704ee`（`chinese-poetry/chinese-poetry`）拉取并重建：

```powershell
cd corpus
python -X utf8 corpus.py fetch --jobs 6
python -X utf8 corpus.py build --report coverage.json
python -X utf8 corpus.py status --require-complete
```

重建完成后，即可运行全库检索与诗云引擎（详见 [poetry-cloud/README.md](poetry-cloud/README.md)）：

```powershell
python -X utf8 -B .agents/skills/compose-wenxin/scripts/find.py corpus query --author 李白 --limit 3
python -X utf8 -B .agents/skills/compose-wenxin/scripts/find.py concordance search --query 明月 --chars 5 --limit 3
python -X utf8 poetry-cloud/cli.py cento --form 五绝 --cues '秋,月,舟,歸' --beam-width 20 --top-k 3
```

---

## 评测摘要（Round 5–7）

- **Round 5（`Holdout-8` 跨模型双盲）**：Gemini + DeepSeek 24 场（48 票，一致率 79.2%，Kappa 0.583），`B-Gated` 总胜率 78.1%（25/32），对冻结基线 A 10–6（62.5%）。
- **Round 6（`Holdout-6B` 跨模型实证）**：DeepSeek 三臂中 `B_v2_lint` 15/24（62.5%）居首；Gemini 跨作者对比中按需使用胜过强制前置流程，确立「工具严格按需选用、绝不强制前置」原则。
- **Round 7（`Holdout-Cloud-6` 真·诗云 v1.0 vs 单遍冠军）**：双方均通过 6/6 硬校验；Gemini + DeepSeek 合并 **`Cloud_v1` 6/12（50.0%）vs `B_gated` 6/12（50.0%）**，一致率 66.7%（4/6，Kappa 0.333），其中在五律联对拼装（`C703`）与旧稿局部颈联迭代（`C706`）上 `Cloud_v1` 以 2–0 全票胜出。详见 [results_cloud6.md](experiments/round7_cloud_eval/results_cloud6.md)。

---

## 离线验证与测试

以下命令均不依赖未入库的大 SQLite 数据库：

```powershell
python -X utf8 -B integrations/build_skill.py --check
python -X utf8 -B -m unittest discover -s form
python -X utf8 -B -m unittest discover -s poetics
python -X utf8 -B -m unittest discover -s integrations
python -X utf8 -B -m unittest discover -s round4/mining
python -X utf8 -B -m unittest discover -s poetry-cloud -p "test_cloud*.py"
```

---

## 更多文档

- [变更日志 CHANGELOG.md](CHANGELOG.md)
- [工程交接 HANDOFF.md](HANDOFF.md)
- [诗云引擎说明 poetry-cloud/README.md](poetry-cloud/README.md)
- [格律校验说明 form/README.md](form/README.md)
- [公开语料说明 corpus/README.md](corpus/README.md)
- [便携技能入口 .agents/skills/compose-wenxin/SKILL.md](.agents/skills/compose-wenxin/SKILL.md)
- [第三方声明 THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

---

## 许可证与第三方声明

本项目原创代码与文档采用 [MIT License](LICENSE)。上游语料（`chinese-poetry`）、韵表（`chinese_word_rhyme`）及词谱来源与授权说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
