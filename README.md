<div align="center">

# Poetry Cloud · 文心诗云

**不再让大模型靠概率盲写古诗——用 33 万唐宋诗词统计、确定性格律校验与局部精英演化，把古典诗词创作变成可验证的人机共创。**

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero%20(Stdlib%20Only)-2EA44F)](#快速开始复制即跑)
[![Offline Tests](https://img.shields.io/badge/Offline%20Tests-160%20Passed-2EA44F)](#离线验证与测试)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-compose--wenxin-7B61FF)](#作为-ai-agent-skill-安装)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**中文** | [English](README_EN.md)

</div>

---

**Poetry Cloud（文心诗云）** 是一套**零外部依赖（纯 Python 3.10+ 标准库）**的古典诗词创作、格律校验、文学知识挖掘与人机共创系统。

它把 **33.2 万篇唐宋诗词与 300 万分句逐字索引**、**平水韵 / 词林正韵 + 22 种权威词体确定性校验**、**49 张双篇诗学对读卡与 Top-1 门控路由**、**真·诗云（Poetry Cloud）v1.0 五层拼装与局部精英演化引擎**，以及可单目录复制即用的便携 Agent Skill **`compose-wenxin`** 整合在同一套离线可复现的工程框架中。

---

## 实景案例：一首现代站台送别五律怎样从“病稿”演化成终稿

以下为第 7 轮跨模型双盲评测中的真实案例 **`C706`**（原稿见 [`examples/wulv_draft.txt`](examples/wulv_draft.txt)，终稿见 [`examples/wulv_final.txt`](examples/wulv_final.txt)，完整共创卡片见 [`experiments/round7_cloud_eval/human_cloud_showcase.md`](experiments/round7_cloud_eval/human_cloud_showcase.md)）：

> **任务约束**：锁定用户原稿前四句（`站台风色紧，挥手入车厢。汽笛惊寒雾，残灯照铁梁。`），重塑后四句，要求写出现代冬夜站台的送别质感、严守平水韵五律格律并消除重字。

<table>
<tr>
<th width="50%">修改前（用户原始草稿 · <code>examples/wulv_draft.txt</code>）</th>
<th width="50%">诗云局部演化终稿（<code>examples/wulv_final.txt</code>）</th>
</tr>
<tr>
<td>

```text
站台风色紧，挥手入车厢。  [用户原句 · 锁定]
汽笛惊寒雾，残灯照铁梁。  [用户原句 · 锁定]
此去路途远，相思夜未央。  ← 第5/6句平仄不合 + 熟套
回身归路黑，独看月如霜。  ← 第7/8句平仄不合 + 重字“路”
```

</td>
<td>

```text
站台风色紧，挥手入车厢。  [用户原句 · 锁定]
汽笛惊寒雾，残灯照铁梁。  [用户原句 · 锁定]
隔窗人影淡，轨外雪痕长。  [L3 局部引爆胜出 · 送别特写]
回望家山黑，凝眸月似霜。  [化用骨架 · 微调]
```

</td>
</tr>
<tr>
<td>

- `form/check.py`：**不合所选谱**（第 5、6、7、8 句平仄不合）
- `form/lint.py`：高敏实词重字 **`路`**（第 5 句第 3 字、第 7 句第 4 字），独字率 `0.975`（39/40）
- 意象层面：“路途远 / 夜未央”滑向空泛套话，与前四句冷峻的现代站台脱节

</td>
<td>

- `form/check.py`：**0 处格律硬错**（`errors: []`；如实提示多音字 `长/望` 与未收现代字 `汽` 待辨读）
- `form/lint.py`：**0 重字、0 告警**，40/40 全独字（`lexical_diversity: 1.00`）
- 局部演化与盲评：L2 初稿颈联为「疏钟穿雪白，孤轨入云长」，L3 锁定前四句后仅对第 5–6 句引爆 7 路候选，经 `elite_guard` 匿名盲比由「隔窗人影淡，轨外雪痕长」晋升，在跨模型双盲评测中 **2–0 全票胜出**

</td>
</tr>
</table>

<details>
<summary>点击查看该案例的逐句位「精品句云抽屉」与一键换句体验</summary>

诗云引擎在输出收敛终稿的同时，会保留每个非锁定句位经过平仄与重字预筛的候选抽屉，作者随时可替换任意一句并触发实时格律/重字复检：

```text
第 7 句抽屉：
  1. 回望归途黑 [化用骨架]
  2. 回首归途黑 [化用骨架]
  3. 回望归程黑 [化用骨架] · 见于 T2、T3
  4. 回望家山黑 [化用骨架] · 见于 T1（当前选用）
  5. 回望长街黑 [化用骨架]

# 一键换句并实时复跑 check.py + lint.py：
python -X utf8 poetry-cloud/cli.py cloud swap --state state.json --slot 7 --drawer-index 1
```

</details>

---

## 系统架构与工作流

```mermaid
flowchart LR
    U["创作需求 / 种子句 / 待改旧稿"] --> M{"按需选路 (Opt-in)"}

    M -->|"Mode 1 · 轻量单遍"| G["Top-1 门控路由<br/>poetics/route_gate.py (49 卡)"]
    G -->|"CARD_TRIGGERED"| C1["单遍成稿 / 局改"]
    G -->|"NO_CARD_NEEDED"| C1

    M -->|"Mode 2 · 真·诗云共创"| L1["L0/L1 三源 0-Token 召回<br/>cloud_miner.py"]
    DB1[("300 万分句逐字库<br/>concordance.sqlite3")] -.-> L1
    DB2[("33 万唐宋挖掘库<br/>wenxin_knowledge.sqlite3")] -.-> L1
    G -.-> L1

    L1 --> L2["L2 句/联拼装与确定性硬筛<br/>cloud_assembler.py (T1/T2/T3)"]
    L2 --> L3["L3 弱句局部引爆 + 精英守卫<br/>cloud_evolve.py (elite_guard)"]
    L3 --> L4["L4 句云抽屉换句与共创卡片<br/>cloud swap / cloud render"]

    C1 --> V["确定性校验与体检<br/>form/check.py + form/lint.py"]
    L2 --> V
    L3 --> V
    V --> OUT["带逐句溯源与格律回执的终稿"]
```

### 核心模块一览

| 模块 | 路径 | 核心能力 | 是否依赖大库 |
|---|---|---|---|
| **便携创作 Skill** | [`.agents/skills/compose-wenxin/`](.agents/skills/compose-wenxin/) | 自包含 29 个资料文件（646 条选本、10 组对读、宋词七家 28 首、49 卡路由与离线格律工具），单目录即插即用 | 免大库 |
| **确定性格律与体检** | [`form/`](form/) | `check.py`（五七言绝律 16 谱式 + 22 种权威宋词正体 + 只读繁简回退 `variant_lookups`）与 `lint.py`（非叠字重字、中二联体检、词体必叠句自动豁免） | 免大库 |
| **诗学对读与门控** | [`poetics/`](poetics/) | 49 条结构问题索引（含 `P13`–`P20` 双篇精读）、`route_gate.py` v2（静默 / 唯一 Top-1 / `TOOL_REDIRECT` 分流 + `register_guard` 语体护栏） | 免大库 |
| **全库文学挖掘** | [`round4/`](round4/) | 扫描 332,867 篇、3,032,670 分句建成的 4.5 MB `wenxin_knowledge.sqlite3` 与 537 意象词表，50ms 级 `cliche` / `author` / `pivot` / `imagery` 统计提示 | 免大库 |
| **真·诗云引擎 v1.0** | [`poetry-cloud/`](poetry-cloud/) | 约束集句 `cento`、繁简锚点炼字 `lianzi`、修改谱系 `lineage`、精英锦标赛 `tournament`、五层共创 `cloud {mine,assemble,burst-prepare,burst-finalize,swap,render}` | 拼装/演化/单测免大库；全库集句与炼字需重建索引 |
| **公开语料与元曲** | [`corpus/`](corpus/)、[`concordance/`](concordance/)、[`yuanqu/`](yuanqu/) | 335 个固定校验分片（332,905 条唐宋诗词、3,009,573 可检分句）+ 内置 11,057 条元曲原文 | 元曲内置；唐宋大库按脚本重建 |
| **跨模型双盲评测** | [`experiments/`](experiments/) | Round 4–7 评测基准、硬检脚本与 Gemini / DeepSeek 匿名双盲原始记录 | 免大库 |

---

## 快速开始（复制即跑）

环境要求：**Python 3.10+**，**零第三方依赖**，克隆仓库后无需下载 870 MB 大库即可直接运行以下命令。仓库 [`examples/`](examples/) 目录已内置 4 份实测样例。

### 1. 格律校验与重字体检（复现首屏案例）

```powershell
# 1) 诊断病稿：立即抓出第 5–8 句平仄不合（退出码 1）
python -X utf8 -B form/check.py check 五律 examples/wulv_draft.txt

# 2) 重字体检：检出第 5 句与第 7 句实词重字「路」（lexical_diversity: 0.975）
python -X utf8 -B form/lint.py --form 五律 --file examples/wulv_draft.txt

# 3) 复检终稿：0 硬错、40/40 全独字（lexical_diversity: 1.0）
python -X utf8 -B form/check.py check 五律 examples/wulv_final.txt
python -X utf8 -B form/lint.py --form 五律 --file examples/wulv_final.txt

# 4) 经典五绝 & 词牌校验（如梦令自动豁免第 5/6 句「争渡，争渡」必叠句）
python -X utf8 -B form/check.py check 五绝 examples/wujue_classic.txt
python -X utf8 -B form/lint.py --form 如梦令/后唐庄宗体 --file examples/ci_rumengling.txt
```

<details>
<summary>查看真实终端输出示例（<code>lint.py</code> 诊断 <code>examples/wulv_draft.txt</code>）</summary>

```json
{
  "tool": "wenxin-form-lint",
  "layer": "LINT_ADVISORY",
  "form": "五律",
  "total_chars": 40,
  "unique_chars": 39,
  "lexical_diversity": 0.975,
  "content_char_repeats": [
    {
      "char": "路",
      "count": 2,
      "severity": "high",
      "positions": [
        {"line": 5, "col": 3},
        {"line": 7, "col": 4}
      ],
      "lines": [5, 7]
    }
  ]
}
```

</details>

### 2. Top-1 诗学门控路由与 50ms 熟套体检

```powershell
# 遇到具体结构难题时，按需召回唯一 Top-1 双篇对读卡（无瓶颈则静默返回 NO_CARD_NEEDED）
python -X utf8 -B poetics/route_gate.py gate --query "律诗中间两联静态写景 怎么让空间时间动起来" --top 1

# 基于 303 万分句统计的熟套搭配提醒（耗时 ~55ms，严格标注 STATISTICAL_HINT）
python -X utf8 -B round4/mining/query.py cliche --text "明月照清风，相思夜未央" --limit 3

# 便携技能离线检索：按动作/章法找古人对照范篇、查宋词七家精读
python -X utf8 -B .agents/skills/compose-wenxin/scripts/find.py route "同一个动作 前后换义" --limit 2
python -X utf8 -B .agents/skills/compose-wenxin/scripts/find.py ci --author 姜夔
```

### 3. 重建完整 300 万分句大库（可选）

为保持仓库轻量，Git 中未提交 `corpus/wenxin.sqlite3`（304 MB）与 `concordance/concordance.sqlite3`（565 MB）。如需启用全库逐句检索、`cento` 跨库集句与 `lianzi` 真实语境炼字，可从固定上游提交 `b8594f81a89752241442f2ce267d6f66f96704ee`（[`chinese-poetry/chinese-poetry`](https://github.com/chinese-poetry/chinese-poetry)）拉取校验并本地构建：

```powershell
python -X utf8 corpus/corpus.py fetch --jobs 6
python -X utf8 corpus/corpus.py build --report corpus/coverage.json
python -X utf8 concordance/index.py build
python -X utf8 concordance/index.py status --check-current
```

构建完成后，即可运行全库检索与真·诗云集句 / 炼字（完整参数见 [`poetry-cloud/README.md`](poetry-cloud/README.md)）：

```powershell
# 锁定「明月松間照」并排除《山居秋暝》其余原句，做零重字 + 主题域连贯剪枝集句
python -X utf8 poetry-cloud/cli.py cento --form 五绝 --lock "1:明月松間照" --exclude-title 山居秋暝 --cues "秋,山,夜,泉,獨" --top-k 8

# 三档真实语料语境炼字（含繁简锚点与统计提示）
python -X utf8 poetry-cloud/cli.py lianzi --draft 孤舟獨泊寒江夜 --position 3 --tone 仄 --top-k 5
```

---

## 作为 AI Agent Skill 安装

仓库内置完整自包含的便携技能包 **[`.agents/skills/compose-wenxin/`](.agents/skills/compose-wenxin/)**（`SKILL.md` 保持 51 行极简，随包自带 29 个参考资料、646 条选本、22 种词体校验、重字体检与 49 卡门控路由，脱离主仓库亦可独立冷启动）。

### 安装方式

直接将 `.agents/skills/compose-wenxin` 目录复制到对应客户端的 Skills 目录即可：

| 客户端 | 目标路径 |
|---|---|
| **Codex / 通用 Agent Skills** | `<项目根目录>/.agents/skills/compose-wenxin` 或 `~/.agents/skills/compose-wenxin` |
| **Claude Code** | `~/.claude/skills/compose-wenxin` |
| **Antigravity / Gemini CLI** | `~/.gemini/config/skills/compose-wenxin` |
| **Cursor / 其他支持项目根读取的客户端** | 直接以本仓库为工作目录打开，自动识别 `.agents/skills/compose-wenxin/SKILL.md` |

### 典型对话触发方式

- **轻量单遍创作 / 格律体检（Mode 1）**：*“用文心帮我写一首冬夜校园停电的五绝，保留‘楼道忽黑’这一刻，成稿后顺手核平水韵和重字。”*
- **定向改稿 / 审读**：*“用文心审读我这首《临江仙》，指出平仄、词林正韵和过片问题，只给最小改动方案。”*
- **真·诗云深度共创（Mode 2，在完整仓库内）**：*“锁定我这句‘一江灯火送归舟’作末句，启动诗云引擎出三条不同立意路线，并给我逐句换句抽屉。”*

---

## 跨模型双盲评测摘要（Round 5–7）

所有架构决策均以独立匿名成对盲评与确定性硬检为依据，不凭主观印象堆叠提示词：

| 轮次 | 评测基准与样本 | 核心实证结论 | 报告入口 |
|---|---|---|---|
| **Round 5** | `Holdout-8`（24 场 / 48 票，Gemini + DeepSeek，一致率 79.2%，κ=0.583） | Top-1 门控 **`B-Gated` 总胜率 78.1%（25/32）**，对冻结基线 A 10–6（62.5%，8/8 跨模型全一致）；证实同窗多稿会稀释诗力，淘汰盲目堆卡。 | [`experiments/round5_eval/`](experiments/round5_eval/) |
| **Round 6** | `Holdout-6B`（DeepSeek 18 场 + Gemini 跨作者 6 场，30/30 硬检通过） | DeepSeek 下单遍 **`B_v2_lint` 15/24（62.5%）居首**；Gemini 跨作者验证强制前置流程会抑制自然诗气，确立**「工具严格按需选用（opt-in）」**原则。 | [`experiments/round6_eval/`](experiments/round6_eval/) |
| **Round 7** | `Holdout-Cloud-6`（双臂均 6/6 硬检通过，Gemini + DeepSeek 合并 12 票） | 真·诗云 v1.0 合并胜率 **`Cloud_v1` 6/12（50.0%）vs 单遍冠军 `B_gated` 6/12（50.0%）**，在**五律联对拼装（`C703`）**与**旧稿颈联迭代（`C706`）**上 **2–0 全票胜出**；同时如实记录长调词单句拆槽的连贯性短板。 | [`results_cloud6.md`](experiments/round7_cloud_eval/results_cloud6.md) |

---

## 离线验证与测试

以下命令均不依赖未入库的大 SQLite 数据库，与 [`.github/workflows/ci.yml`](.github/workflows/ci.yml) 保持完全一致（总计 **160 项离线测试**）：

```powershell
python -X utf8 -B integrations/build_skill.py --check
python -X utf8 -B -m unittest discover -s form
python -X utf8 -B -m unittest discover -s poetics
python -X utf8 -B -m unittest discover -s integrations
python -X utf8 -B -m unittest discover -s round4/mining
python -X utf8 -B -m unittest discover -s poetry-cloud -p "test_cloud*.py"
```

---

## 更多文档与许可证

- [变更日志 CHANGELOG.md](CHANGELOG.md) · [诗云引擎详述 poetry-cloud/README.md](poetry-cloud/README.md) · [格律与重字体检说明 form/README.md](form/README.md) · [公开语料说明 corpus/README.md](corpus/README.md)
- 本项目原创代码与文档采用 **[MIT License](LICENSE)**。上游语料（`chinese-poetry`）、韵书字表（`chinese_word_rhyme`）及词谱来源说明见 **[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)**。
