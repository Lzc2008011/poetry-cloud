# 离线工具

复制整个 `compose-wenxin` 目录即可离线使用。以下命令在该目录执行，使用 Python 3.10+ 标准库。每条命令中的路径都可以替换成绝对路径。

```powershell
python -X utf8 -B scripts/find.py line 月 --length 5 --limit 8
python -X utf8 -B scripts/find.py work 漁翁 --collection anthology --limit 3
python -X utf8 -B scripts/find.py work anthology:205 --limit 1
python -X utf8 -B scripts/find.py work 望月怀远 --collection selected
python -X utf8 -B scripts/find.py comparative wx-compare-01
python -X utf8 -B scripts/find.py work WX-tang-043
python -X utf8 -B scripts/find.py ci --author 姜夔
python -X utf8 -B scripts/find.py card 体物
python -X utf8 -B scripts/find.py book 文心雕龙
python -X utf8 -B scripts/find.py problem 景仍人异 --rank both --limit 5
python -X utf8 -B references/form/check.py book
python -X utf8 -B references/form/check.py check 五绝 正文.txt
python -X utf8 -B references/form/check.py slot 五绝 仄起首句不入韵 2 候选.json --rhyme 十一尤
```

| 命令 | 取证方式 |
|---|---|
| `line` | 按原录文字形查分句。返回原句、上下文、篇内分句位和来源。按字数筛时计算返回分句的字符数，遇夹注须另核。简繁分别检索，聚合后保留引用版本。 |
| `work` | 查篇名、作者或 ID，返回原分段全文和版本。选本为 646 条录文，其中唐诗 366 条、宋词 280 条；另附精选古典范例，可按 `--collection` 切换。 |
| `comparative` | 通过组 ID、问题、作者、作品名或作品 ID 查十组对读。查无关键词时可省略，直接浏览十组。 |
| `ci` | 按 ID、作者、词牌、首句或正文关键字检索七家 28 首精读，包含原分段、阅读说明和来源。可用 `--author` 精确筛作者。 |
| `card` | 用当前写作困难查技法卡，查看原例、操作、反例和边界。 |
| `book` | 查诗学六书联读札记，返回篇次、引句、作品赏读、修改操作及其来源。 |
| `problem` | 返回预先研究的三个问题的原文候选。用 `--rank both` 对照字面检索和问题检索。研究结果的「来源记录ID」可用 `work anthology:编号` 复查。 |
| `form/check.py` | 展示谱式、韵书；核对整首或按句位筛候选。可以把 `line` 输出保存成 UTF-8 JSON，直接交给 `slot`。 |

研究表包括 [汉字频次](characters.tsv)、[意象词频](dictionary-frequency.tsv)、[共现](cooccurrence.tsv)、[句位](positions.tsv) 和 [分母](denominators.tsv)。阅读 [研究说明](research.md) 和 [研究清单](research-manifest.json) 后再引用统计数字。格律谱式、退出码和异读裁定见 [格律说明](form-guide.md)。

完整项目更新资料后，在项目根目录执行 `python -X utf8 -B integrations/build_skill.py` 刷新随包镜像，再加 `--check` 核对 SHA-256 和语料研究版本。离线查询和格律工具只读取本目录的 `references`。

## 完整项目检索

技能目录位于文心项目内时，自动定位项目脚本。单独复制技能后，需要扩大检索范围时，可给命令指定已有的完整项目目录。下列路径为示例，替换为本地实际路径。

```powershell
python -X utf8 -B scripts/find.py corpus --project C:/projects/wenxin query --author 李白 --limit 3
python -X utf8 -B scripts/find.py concordance --project C:/projects/wenxin search --query 明月 --chars 5 --limit 3
python -X utf8 -B scripts/find.py concordance --project C:/projects/wenxin slot 五绝 2 --variant 仄起首句不入韵 --query 江 --limit 3
```

两个命令分别转交给项目的 `corpus/corpus.py` 与 `concordance/index.py` 并直接返回其输出与退出码。子命令、参数与语料覆盖可用 `corpus --help`、`corpus status`、`concordance --help`、`concordance status --check-current` 查询。

## 按写作问题调取

`python -X utf8 scripts/find.py route "声音断了 谁接着说" --limit 3` 返回 41 条知识索引中与查询重合的条目，含命中词、来源及可执行的下一条查询。用题面词查不到，可分别换成动作、时序或视角。检索按中文二三字片段和短语重合排列，空数组表示当前索引未找到候选。

`study P07` 读双篇比较和改动实验。用 `work P07a`、`work P07b` 查各自来源。也可按篇名查新增底本，例如 `work 葬花吟 --collection paired`。每条都标有录文范围，《葬花吟》离线附本组引用的两行，全文回到程甲本第二十七回。遇同题异篇，可查首段开头（如 `work 山中相送罷`），并核作者、底本与句位。

## 第五/六轮实证晋升工具（随技能包自包含离线可用 + 完整项目扩展）

以下工具经 `Holdout-8` 与 `Holdout-6B` 跨模型双盲评测验证后晋升；均遵循**按需调用**原则（不作为强制前置流程，避免干扰自然诗气）：

```powershell
# 1. 随包离线 L3 Top-1 门控路由 v2（49 卡含 P13–P20，含集句 TOOL_REDIRECT 与 register_guard）
python -X utf8 -B references/route_gate.py stats
python -X utf8 -B references/route_gate.py gate --query "律诗中间两联总是静态平行写景怎么办" --top 1 --include-card

# 2. 随包离线 L1 形式底座（22 种词牌 + 只读繁简查韵 + 重字/合掌体检 lint）
python -X utf8 -B references/form/check.py check 蝶恋花/冯延巳体 正文.txt
python -X utf8 -B references/form/lint.py --form 七律 --text "待检正文"

# 3. 完整项目内按需扩展：L2 全库挖掘活检索（STATISTICAL_HINT）与 L4 诗云 v0.4（集句 Top-8 候选 + 炼字）
python -X utf8 -B round4/mining/query.py cliche --text "秋风萧瑟月明时，独倚阑干断肠悲"
python -X utf8 -B poetry-cloud/cli.py cento --form 五绝 --lock '1:野曠天低樹' --exclude-title 宿建德江 --cues '寒,江,夜,舟,潮' --top-k 8
python -X utf8 -B poetry-cloud/cli.py lianzi --draft 春風又綠江南岸 --position 4 --tone 仄
```

> 实证边界说明：单遍 `B-Gated + lint` 在 `Holdout-6B` 上对冻结基线 A 取得 **8–4（66.7%）** 且胜过物理隔离双路 `C4_isolated`（4–2），因此自动多稿锦标赛（`tournament.py`）仅保留为实验性 CLI 工具，不纳入默认创作流。

## 第七轮晋升：真·诗云引擎 v1.0（按需深度共创双模式）

当任务不仅是“快速写出一首成品”（默认 Mode 1：轻量单遍 + 按需 `route_gate`/`lint`），而是用户希望**围绕种子句/场景/情绪做大量古今句检索拼装、多路线初稿演化、旧稿局部弱联精修或逐句位抽屉换句**时，可按需启用完整项目内的 Mode 2（`poetry-cloud/cli.py cloud`）：

```powershell
# L0+L1：0-Token 三源离线素材云召回（33万库古句原引 + 避熟套统计 + 49卡门控）
python -X utf8 -B poetry-cloud/cli.py cloud mine --seed seed.json --out brief.json --lines-per-slot 20

# L2：0-Token 句/联级组合大浪淘沙（格律/重字/禁字/时空连贯硬筛 → T1/T2/T3 + 逐句位精品抽屉）
python -X utf8 -B poetry-cloud/cli.py cloud assemble --pool pool.json --out assembled.json --top-k 3

# L3：锁定其余句位与用户原句，仅对 1 句或 1 联做二次句云引爆 + 匿名盲比 + 精英保留（零退化）
python -X utf8 -B poetry-cloud/cli.py cloud burst-prepare --input burst_req.json --blind-out blind.json --key-out key.json
python -X utf8 -B poetry-cloud/cli.py cloud burst-finalize --key key.json --verdict judge.json --output burst_res.json --lineage poetry-cloud/cloud-evolution.jsonl

# L4：真人交互换句（按抽屉序号或自拟新句，实时格律/重字体检）+ 渲染 Markdown 诗云共创卡片
python -X utf8 -B poetry-cloud/cli.py cloud swap --state state.json --slot 7 --drawer-index 1 --out state2.json
python -X utf8 -B poetry-cloud/cli.py cloud render --state state2.json --out cloud_card.md
```

> 第七轮 `Holdout-Cloud-6` 跨模型双盲实证边界（`Cloud_v1` vs `B_gated` 合并 **6–6 / 50.0%**，双臂均 **6/6 硬校验通过**）：
> - `Cloud_v1` 彻底消除第五轮全篇同窗多稿稀释断崖（21.9% → 50.0%），并在**多联律诗联对拼装**（`C703`）与**旧稿局部弱联迭代**（`C706`）上以 **2–0 跨模型全票胜出**，同时交付 3 路线对照、四态溯源标签与逐句位抽屉供作者一键换句；
> - 60 字中长调词（`C704`）若拆成 10 个孤立单句槽拼装，易损失跨句气脉并出现中等级实词复现，建议填词场景优先按片/句组联结或先由 Mode 1 起骨再用 `cloud burst` 局部精修。
