# Poetry Cloud · v1.0（诗云引擎：mine → assemble → burst → swap → render）

纯 Python 3.10+ 标准库，离线运行。以下命令从项目根目录执行。只读资源通过 `common.py` 接入：`concordance/concordance.sqlite3`（3,009,573 分句）、`form/check.py` 与 `form/patterns.json`。`cento --coherence-filter` 另只读接入 `round4/mining/imagery_lexicon.json`（537 意象、14 语义大类）；`lianzi --mining-hint` 另只读接入 `round4/mining/wenxin_knowledge.sqlite3`。不创建或更新任何语料库。

v0.3 新增：`form/patterns.json` 全部 22 种词牌的自动适配（含 `临江仙/贺铸体`、`水调歌头/苏轼体`）、集句 `--exclude-title`、默认开启的时空/季节冲突过滤、炼字 `mining_hint` 统计提示，以及 L4 C3 精英保留匿名两两锦标赛 `tournament`。

v1.0 新增 L0/L1 种子蓝图与三源素材云（`cloud_miner`，R7-W1）、L2 确定性句/联级拼装（`cloud_assembler`），以及本轮的 L3 局部弱句二次引爆与 L4 人机共创入口（`cloud_evolve` + `cli.py cloud`）。L0–L4 五个层面共用同一份 `form/check.py` 与 `form/lint.py`，全部 0 Token、纯标准库、确定性。

v0.4 针对第五轮 `Holdout-8` 的 `HO07` 败因（锁定“明月松間照”写秋山夜泉独行，束搜索末句却拼入夏荷水阁的“晚水獨芙蓉”）做了三项升级：① 默认开启的 `--coherence-filter` 主题域偏移/脱节末句防线，含跨场景冲突剪枝与第 5 个 Pareto 维 `theme_coherence`；② `--top-k 8` 的第 2/3/4 句互异择优，避免近似稿挤占候选；③ 每首诗的 `coherence_audit` 可解释审计。全部规则为轻量、可解释的编辑启发式，不引入外部模型。

## 约束集句（PC01、PC02）

```powershell
python -X utf8 poetry-cloud/cli.py cento --form 五绝 --cues '秋,月,舟,歸' --beam-width 20 --top-k 3
python -X utf8 poetry-cloud/cli.py cento --form 七绝 --lock '1:夜半鐘聲到客船' --cues '月,舟,江,夜'
python -X utf8 poetry-cloud/cli.py cento --form 五绝 --lock 'any:白日依山盡' --rhyme 七阳
python -X utf8 poetry-cloud/cli.py cento --form 如梦令 --variant 后唐庄宗体 --cues '春,花'
python -X utf8 poetry-cloud/cli.py cento --form 临江仙/贺铸体 --cues '春,花'
python -X utf8 poetry-cloud/cli.py cento --form 五绝 --lock '1:明月松間照' --exclude-title 山居秋暝 --cues '月,松,泉,石'
python -X utf8 poetry-cloud/cli.py cento --form 五绝 --lock '1:明月松間照' --exclude-title 山居秋暝 --cues '秋,山,夜,泉,獨' --top-k 8
python -X utf8 poetry-cloud/cli.py cento --form 五绝 --lock '1:明月松間照' --exclude-title 山居秋暝 --cues '秋,山,夜,泉,獨' --no-coherence-filter
python -X utf8 poetry-cloud/cli.py cento --form 五律 --dynasty '唐,宋' --exclude-author 杜甫
```

支持五绝、七绝、五律、七律，以及 `form/patterns.json` 的全部 22 种具体词体，无须在 poetry-cloud 内维护第二份词牌清单。近体诗的 `--variant` 是“仄起首句不入韵”等谱名；词体使用完整名（如 `如梦令/后唐庄宗体`）或词牌加 `--variant`。同名多体不自动猜测；唯一短名（如 `临江仙`、`水调歌头`）可直接使用。`--rhyme` 使用对应韵书的精确部名（如平水韵“七阳”，词林正韵“第一部”）；对所有独立韵组生效，换韵词体宜留空。

`--lock` 可重复，槽位从 1 开始；`any:` 表示至少出现一次。锁定句必须逐字存在于当前筛选条件下的语料中，不转换繁简。`--cues '1:秋,any:月,舟'` 是软线索，支持繁简检索扩展；不带句位即全篇线索。`--dynasty`、`--genre` 接受逗号分隔的数据库原值，`--exclude-author` 可重复或逗号分隔。语料召回先取至多 12,000 条线索命中，再取至多 6,000 条通用候选，每句长独立查询；有界搜索不保证找全或必有结果。

### 排除原诗（`--exclude-title`）

`--exclude-title` 可重复，也可用逗号分隔多个标题，按“规范化全名”精确匹配，繁简与常见异体兼容（如 `枫桥夜泊` 可排除语料题名 `楓橋夜泊`）。匹配只用于筛选标题，不改写任何原句。锁定句本身始终保留，因此可以锁定王维“明月松間照”，同时用 `--exclude-title 山居秋暝` 排除《山居秋暝》中除锁定句外的全部句子。返回结果的 `exclude_titles` 记录实际请求的标题。

### 时空/季节冲突过滤

默认开启，`--allow-season-conflict` 关闭。过滤只处理“跨句硬拼”，不评价单句内部：春（春/桃/桃李/杏/梨/燕/鶯/芳菲等）与冬（冬/雪/冰/霜/臘等）、夏（夏/荷/蓮/蟬/榴等）与冬，以及昼（朝/晨/曉/晝/旭/平明等）与夜（夜/宵/更漏/三更/五更/殘更等）不得由不同原句各执一词地拼在同一首里。若某一原句本身同时并用两组提示，视为该原句的既有写法而豁免；若 `--cues` 显式同时提到两组，或锁定句集体显式提供两组，也豁免。`南朝`、`六朝`、`朝廷`、`知曉`、`燕山` 等复合词会先屏蔽，避免把朝代义、知悉义或地名误当时段/季节词。返回结果中的 `season_conflict_filter` 给出是否启用、豁免组合与被剪枝的候选数；该规则是可解释的轻量启发式，不是诗歌语义终判。

### 主题域/末句连贯过滤（v0.4，`--coherence-filter`）

默认开启，`--no-coherence-filter` 关闭。该层只读 `round4/mining/imagery_lexicon.json` 的 14 个意象大类（537 个概念），并以常见物候字补充单字意象；不改写任何原句。

1. **主题核心域**：从 `--cues` 与 `--lock` 的字面词项识别场景域，如 `山林泉石/秋令/夜月/獨行羈旅/江河水域`，同时得到 14 类意象集合。`--cues '秋,山,夜,泉,獨'` + 锁定“明月松間照”即得到“秋山夜泉独行”核心域。
2. **跨场景冲突剪枝**：主题为秋令/冬雪时，未在 `--cues` 或锁定句显式出现的夏春水阁花卉（芙蓉/荷/蓮/菱/藕/桃/杏/梨/海棠/牡丹，及春风/东风/柳絮等）会被剪除；主题为山林泉石/田园闲居时，未显式出现的边塞朝堂词（胡塵/烽火/將軍/金鑾/帝城/鐵馬/干戈等）会被剪除。若 `--cues '荷,水,秋'` 显式提到荷，则“水鄉荷塘”进入主题核心域，整类自动豁免，不会误伤。单句原文自身并用冲突双方（如“秋荷”“驪山宮殿”）沿用既有单句豁免原则。
3. **末句连贯与收束**：末句（第 4 句或词体收束句）必须承接主题核心域，或前文已出现的一个实质性视觉/听觉/行动大类；仅共享颜色、时段、称谓、身体部位等泛化类别不算承接。完全没有承接候选时按前缀局部回退，保证搜索可行。第 5 个 Pareto 维 `theme_coherence` 综合“主题链接比例 + 相邻句 14 类意象 Jaccard + 末句收束 + 脱节/断尾惩罚”，与原有四维一起参与前沿，不压成单一总分。

每首诗返回 `coherence_audit`：`theme_categories`、`theme_domains`、`line_categories`、`line_domains`、`closing_line_connected`、`closing_line_support`、`off_topic_terms_in_poem`、`filtered_off_topic_candidates`（本次搜索被剪除的脱节原句数）与 `rule`。顶层 `coherence_filter` 另给出 `enabled/active`、`pruned_candidates`、`pruned_closing_lines`、`lexicon_concepts`（实测 537）。这些都是编辑启发式，不是诗歌语义终判。

### 搜索与输出

每个句位按韵部保留候选，再按韵组状态分别做 Pareto 束剪枝，`--beam-width` 限制每种韵组状态的束宽。五个最大化维度分别是：单一韵书读法字比例、线索命中比例、作者及用字多样性、相邻句意象类别 Jaccard 交集、v0.4 的 `theme_coherence`。多样性维度取作者比例与不同字比例的均值，再减去所有跨句重复字的额外出现句数；每增加一次重复扣 1 分，显著超过一般多样性收益。不把五维压成单一总分。超宽前沿轮流选各维极值（常量维不参与排序），成篇后再次取全体候选的 Pareto 前沿，至多输出 `--top-k` 首。最终 `--top-k` 选择带正文互异门控：优先保证任意两首在第 2 句起的正文最多共用一句，避免 8 首里 6 首只是换了一个无关字；候选不足时依次放宽到共用两句、再不设门控，保证输出数量。非韵句位把全部合格句合成一个有界多样化池；韵句位按韵尾分组保留候选，避免长词体把每个韵组都乘进同一句位。

`form/check.py` 的繁简回退读音是最终校验依据，搜索的句位适配与韵尾判定复用同一 `lookup_readings()`，避免“搜索认为合律、整篇复核却不认”的分叉。严格搜索无解时，依次尝试：①一个虚字或线索字可比重字上限多出现一次；②容忍多音/未收字的“待人工辨读”句位。每个结果用 `reading_review_used` 标明是否动用了第二级回退；最终整篇仍须通过 `prosody.check()` 且所选谱式无错误。

每个韵部的有界候选池保留一半线索优先句，另一半按新增汉字覆盖贪心选择。`--max-char-repeat` 默认 `1`：束扩展时硬性拒绝跨句重字。统计的是同一汉字出现的句数，句内叠字计一次；保持原字形，不改写原句。如梦令等谱式明确指定的叠句只豁免重复的目标句位（如第 6 句），第 5 句仍参加与其他句位的重字比较。可显式设置 `--max-char-repeat 2`。仅当严格搜索无解时，才运行有界放宽：最多一个虚字或主题线索字可以比设定上限多出现一处，其他字仍遵守上限，不放宽平仄、押韵、锁句及出处条件。返回 `repeated_non_repeat_chars`（字→出现句数，不含豁免叠句）、`repeat_relaxation_used` 及 `max_char_repeat`。

每首返回原句出处、作者、篇名、分句/作品 ID、原始 URL、上下句和原段落。所有原句均为 `VERBATIM_CORPUS_LINE`。最后直接调用 `common.prosody.check()` 整篇复核，并检查所选谱式的结果，拒绝“不合所选谱”。一般候选要求句位确定；用户锁定的原句若有韵书未收字或多音，保留“待人工辨读”及具体原因，不将其标成确定合律。共享校验器现已对部分繁体字形做只读回退（如 `烏→乌`、`滿→满`），《楓橋夜泊》首句“月落烏啼霜滿天”第五字按严格平仄不合原谱，故七绝锁定示例改用同诗合律的“夜半鐘聲到客船”。整篇报告只覆盖现有校验器实现的项目，不包含语义对仗审美评定。

## 炼字探索（PC03）

```powershell
python -X utf8 poetry-cloud/cli.py lianzi --draft 春風又綠江南岸 --position 4 --tone 仄
python -X utf8 poetry-cloud/cli.py lianzi --draft 孤舟獨泊寒江夜 --position 3 --tone 仄 --top-k 5
python -X utf8 poetry-cloud/cli.py lianzi --draft 春江水暖 --position 4 --tone 平 --rhyme 七阳 --book 平水韵
python -X utf8 poetry-cloud/cli.py lianzi --draft 人影落阶棱 --position 3 --tone 仄
python -X utf8 poetry-cloud/cli.py lianzi --draft 春風又綠江南岸 --position 4 --tone 仄 --no-mining-hint
```

字位从 1 开始，`--book` 可选平水韵或词林正韵，默认唐宋语料。`common.py` 提供 556 组去重字对（含常见异体及一对多查询线索），覆盖阶/階、灯/燈、摇/搖、临/臨、灭/滅、发/發髮、叹/歎嘆等；重叠组双向合并，每个线索最多扩展 64 种组合并保留输入原词。所有扩展仅用于查询锚点，不转换证据原句、目标候选字或锁定句，也不补造共享韵书的读音。

两级检索均先过滤目标字的指定平仄及韵部：

1. `strict_both_neighbors`：与草稿同句长、同目标字位，左右邻字均匹配繁简扩展锚点；边界字只检查存在的一侧。
2. 严格候选不足 `top_k * 3` 个不同字时，启用 `single_neighbor_backoff`：召回跨句长、跨字位的真实单侧邻字搭配，并补充同句长同字位的高频古典实词。后者不声称匹配草稿邻字。

排序依次参考严格双侧次数、单侧搭配次数、同字位实词次数；相对等分为“稳妥常见”“清新生动”“奇崛反常”，每档最多 `--top-k` 字。返回顶层和逐字 `context_level`、`backoff_used`、`strict_candidate_count`，以及逐字 `both_neighbors_count`、`collocation_count`、`same_position_count`。每条证据的 `context_match` 给出实际字位及依据（`both_neighbors_same_length_position` / `single_neighbor` / `same_position_content_word`）。三档是频次启发式，不能保证清新或奇崛；极窄的朝代、体裁、韵部筛选仍可能无解。

### 统计提示（`--mining-hint`，默认开启）

若本地存在 `round4/mining/wenxin_knowledge.sqlite3`，只读加载其 `cooccurrence_pairs` 与 `novel_collocations` 两张表，并为每个候选字补充 `mining_hint`。上下文核心意象由 `round4/mining/imagery_lexicon.json` 的词项命中、目标位左右邻字及替换后可能形成的双字组合共同确定；查询键做繁简扩展，但不改写草稿或数据库文本。命中时返回：

```json
{
  "layer": "STATISTICAL_HINT",
  "familiar_collocation": true,
  "novel_collocation": false,
  "familiar": [{"a": "春風", "b": "入", "support": 179, "npmi": 0.0859, "...": "..."}],
  "novel": [],
  "context_terms": ["春風", "江", "江南", "月"]
}
```

`familiar` 是 `cooccurrence_pairs` 的分句共现统计（熟搭配提醒），`novel` 是 `novel_collocations` 的跨作者较新搭配（候选提取线索）。二者都只是 `STATISTICAL_HINT`：高频不等于佳句，低频或高凝聚也不等于艺术新颖。数据库缺失、无命中或读取失败时该字段为 `null`；`--no-mining-hint` 可完全关闭查询。

每字附 1–3 条真实分句证据、相邻上下文、两本韵书全部读法与满足条件的读法。平仄和韵部须在同一个读法上同时成立。多音字明确提示按词义辨读。目标字替换后的草稿标记 `EDITORIAL_SUBSTITUTION`，不冒充古人原句；只约束目标字，不声称整句或整篇已合律。

## 修改谱系（PC04）

```powershell
python -X utf8 poetry-cloud/cli.py lineage --file poetry-cloud/drafts.jsonl --add poetry-cloud/node.json
python -X utf8 poetry-cloud/cli.py lineage --file poetry-cloud/drafts.jsonl --format markdown
python -X utf8 poetry-cloud/cli.py lineage --file poetry-cloud/drafts.jsonl --best 清新
```

`node.json` 例：

```json
{
  "session_id": "session-1",
  "draft_id": "draft-1",
  "conception_id": "river-night",
  "operation": "draft",
  "literary_intent": "江夜孤舟",
  "cost_and_gain": "初稿待推敲",
  "aesthetic_axis": ["清新"],
  "text": "孤舟獨泊寒江夜",
  "provenance": {"source_type": "HUMAN_ORIGINAL"},
  "budget_cost": {"model_calls": 0, "estimated_tokens": 0}
}
```

追加修改时给新的 `draft_id` 和已有 `parent_id`；父子须同 session，`generation` 自动增加，`conception_id` 默认继承。操作支持 `draft/cento/lianzi_char/revise/branch/select/import/prosody_check`。保存全部约定字段，可另传 `evaluation` 数值维度；`--best` 在指定审美轴内按这些维度取 Pareto 分支，不加权总分，缺失维度按 0 计。预算为非负有限数，不自动估算模型消耗。

出处类别支持 `HUMAN_ORIGINAL/AI_GENERATED/VERBATIM_CORPUS_LINE/CENTO`。后两类必须有 `provenance.lines` 数组，逐条回库校验并与正文对齐。JSONL 追加写入，重启可读；单进程使用。日志路径强制限制在 `poetry-cloud/`。JSON 导出包含全部节点；Markdown 摘要亦保留完整记录。导出打印到标准输出，需要文件时重定向到 `poetry-cloud/`。

## L4 C3 精英保留匿名锦标赛（`tournament`）

第四轮双盲实验的结论是无精英保留的多轮批改（C2）可能把好初稿改平庸。C3 因此强制：**所有通过硬校验的初始初稿永久留在候选池**；修改稿只能作为新增候选进入匿名两两锦标赛，且必须真实击败全部初稿才能胜出。任何“改稿未赢初稿”的情况都由初稿胜出，并在结果中显式记录。

### 候选池 JSON

```json
{
  "task_id": "river-night-2026-11-30",
  "form": "五绝",
  "rhyme_book": "平水韵",
  "forbidden_chars": ["雪"],
  "forbidden_terms": ["明月"],
  "candidates": [
    {"id": "D1_clean", "role": "D1_clean", "text": "白日依山盡\n黃河入海流\n欲窮千里目\n更上一層樓"},
    {"id": "D2_gated", "role": "D2_gated", "text": "空山新雨後\n天氣晚來秋\n明月松間照\n清泉石上流"},
    {"id": "R1_surgical", "role": "R1_surgical", "parent_id": "D1_clean", "note": "只换末句第五字", "text": "白日依山盡\n黃河入海流\n欲窮千里目\n更上最高樓"}
  ]
}
```

- `form` 支持绝句、律诗、`form/patterns.json` 中全部 22 种词体，以及含“古风/古風/歌行/乐府/樂府”的自由体式。自由体式跳过 `form/check.py` 的格律检查，仍执行正文格式与禁用字词检查。
- `forbidden_chars`/`forbidden_terms` 按字面及繁简/异体查询扩展同时检查（禁用“花”也会命中“華”）。
- `role` 以 `R` 开头或带 `parent_id` 视为修改稿；其余为初稿。初稿与修改稿只要硬校验通过就全部进入配对。

### prepare

```powershell
python -X utf8 poetry-cloud/cli.py tournament prepare --input poetry-cloud/pool.json --blind-out poetry-cloud/blind.json --key-out poetry-cloud/key.json
```

`prepare` 对每个候选执行真实 `form/check.py`（绝句/律诗/22 词牌）与禁用字词硬检验，淘汰硬不合规稿；对全部通过者做两两配对。配对用 `sha256(task_id)` 派生种子，逐对确定性随机分配 `Alpha`/`Beta`。`--blind-out` 只含 `task_id`、体式、题面说明与 `{matchup_id, alpha:{text}, beta:{text}}`，彻底剥离 `id/role/note/parent_id`；`--key-out` 保存 seed、候选、硬校验结论与 `matchup_id → alpha_id/beta_id` 解密映射。相同 `task_id` 与候选集合会得到完全相同的匿名分配。

### 评委裁决 JSON

单评委：

```json
{
  "reviewer": "gemini-2.5-pro",
  "matchups": [
    {"matchup_id": "M001", "winner": "Alpha", "reason": "意象更连贯"},
    {"matchup_id": "M002", "winner": "Tie"}
  ]
}
```

双评委可传两份文件；`winner` 接受 `Alpha/Beta/Tie`（也接受 `A/B/平/平局` 等别名）。也支持 `{"reviewer": "...", "verdicts": {"M001": "Alpha"}}` 的对象写法。未知或重复的 `matchup_id` 会直接报错，不静默丢弃。

### finalize

```powershell
python -X utf8 poetry-cloud/cli.py tournament finalize --key poetry-cloud/key.json --verdict poetry-cloud/judge-gemini.json --verdict poetry-cloud/judge-deepseek.json --output poetry-cloud/result.json --lineage poetry-cloud/tournament.jsonl
```

`finalize` 解码 Alpha/Beta，按场多数票汇总（跨评委平票记 Tie），计算每名候选的 Copeland 分（胜 +1、负 -1、平 0）与胜率。排序先看 Copeland，再看对初稿的直接净胜场，再看胜场数。随后执行精英保留：

1. 初稿始终有资格夺冠。
2. 修改稿只有在与**每一位**初稿的直接对决中都取得净胜（必须真实胜出，平局不算）才有资格夺冠。
3. 若总 Copeland 最高者是未通过上述检验的修改稿，则由排名最高的合格初稿/合格修改稿胜出；被拦下的修改稿记入 `elite_guard.blocked_revisions`。

输出透明记录 `winner_id`、`winner_role`、`winner_is_initial`、`revision_beat_initial`（修改稿是否真正击败全部初稿；无初稿时为 `null`）、逐场票型、`standings`、`inter_reviewer_agreement`（跨评委对同一场的归一化选择一致率；单评委为 `null`）与 `elite_guard`。`--lineage` 可选，使用 `lineage.py` 追加每个候选节点（初稿 `draft`、修改稿 `revise`）和一条 `select` 胜者节点；日志路径仍强制限制在 `poetry-cloud/`。

## v1.0 诗云端到端（`cloud`）

一条命令链把「种子 → 素材云 → 定稿池 → 完整初稿 → 局部引爆 → 真人换句 → 共创卡片」串起来：

```text
L0 种子蓝图  cloud_miner.build_blueprint
L1 三源素材云 cloud_miner.mine_cloud       （原句云 / 统计提示 / 知识卡）
L2 确定性拼装 cloud_assembler.assemble_cloud（0 Token 束搜索 + 多路线择优）
L3 局部引爆  cloud_evolve.prepare/finalize_local_burst（匿名盲比 + 精英保留）
L4 人机共创  cloud_evolve.swap_slot / render_cloud_card（换句 + 体检 + 卡片）
```

### 1. 素材云与拼装

```powershell
python -X utf8 poetry-cloud/cli.py cloud mine --seed poetry-cloud/seed.json --out poetry-cloud/brief.json --lines-per-slot 20
python -X utf8 poetry-cloud/cli.py cloud assemble --pool poetry-cloud/pool.json --out poetry-cloud/assembled.json --top-k 3
```

`cloud mine` 等价于 `cloud_miner.mine_cloud`；`cloud assemble` 调用 `cloud_assembler.assemble_cloud`，并在输出中补上 `forbidden_chars/forbidden_terms/cues/user_seed_lines` 等约束字段，便于下游把 assembler 输出直接当作「诗云状态」使用。`cloud_evolve.pool_from_brief(brief)` 提供 brief → 定稿池的无损桥接（原句一律 `VERBATIM_CORPUS`，不改写字形）。

`assemble_cloud` 的输出（`trajectories` T1/T2/T3、`slot_drawers`、`filter_stats`、`theoretical_combinations` 等）可以**原样**传给 `cloud_evolve` 的任一函数；`normalize_state` 会把它归一为 `wenxin-cloud-state/v1`，不改动任何句位与原句。

### 2. 局部弱句二次引爆（`burst-prepare` / `burst-finalize`）

```powershell
python -X utf8 poetry-cloud/cli.py cloud burst-prepare --input poetry-cloud/burst.json --blind-out poetry-cloud/blind.json --key-out poetry-cloud/key.json
python -X utf8 poetry-cloud/cli.py cloud burst-finalize --key poetry-cloud/key.json --verdict poetry-cloud/judge.json --output poetry-cloud/burst-result.json --lineage poetry-cloud/cloud-evolution.jsonl
```

`burst.json` 是引爆请求，两种写法等价：

```json
{
  "state": { "...": "assembled.json 原样放入，或 wenxin-cloud-state/v1" },
  "target_slots": [3],
  "replacement_candidates": [
    {"text": "竹喧归浣女", "provenance": "VERBATIM_CORPUS"},
    {"slot": 3, "text": "独钓寒江雪", "provenance": "DERIVED_ORIGINAL"}
  ]
}
```

联对引爆时把 `target_slots` 写成 `[5, 6]`，候选写成 `{"slots": [5, 6], "lines": ["……", "……"], "provenance": ["ADAPTED_SYNTAX", "DERIVED_ORIGINAL"]}` 即可；候选只可触碰本轮 `target_slots`。

也可直接把 `target_slots` 与 `replacement_candidates` 嵌在 assembler 输出 JSON 里。规则：

1. **只动目标句位**：除 `target_slots` 外全部句位锁定；若目标触碰 `exact` 锁定的 `USER_SEED`，`prepare` 直接报错拒绝，绝不篡改用户原句。
2. **确定性硬筛**：替换句先按句长嵌回完整全篇，再跑 `form/check.py`（体式/平仄/押韵）+ `form/lint.py`（high 级不规则重字不得高于原稿）+ 禁字禁词；未过者进入 `rejected` 并逐条给出理由。
3. **100% 匿名对决**：通过硬筛的 `R1_slot_3…` 与原全篇 `D0_original` 一起交给 `tournament.prepare`；`blind.json` 只含诗文本与 `matchup_id`，`key.json` 保存解密映射，并附带 `burst` 元数据（目标句位、替换句、原状态）。
4. **精英保留、零退化**：`burst-finalize` 复用 `tournament.finalize`。只有**真实击败** `D0_original` 的局部替换稿才晋升；否则稳守原稿，`promoted=false`，被拦下的改稿记入 `elite_guard` 与演化谱系。`--lineage` 用 `lineage.py` 追加原稿（`draft`）、每个替换稿（`revise`，标注是否被守卫拦截）与胜者（`select`）节点。

### 3. 真人换句（`swap`）

```powershell
python -X utf8 poetry-cloud/cli.py cloud swap --state poetry-cloud/assembled.json --slot 3 --drawer-index 3 --out poetry-cloud/state-2.json
python -X utf8 poetry-cloud/cli.py cloud swap --state poetry-cloud/state-2.json --slot 3 --text "独钓寒江雪" --provenance USER_SEED --out poetry-cloud/state-3.json
```

`--drawer-index K` 取该句位精品句云抽屉的第 K 条（从 1 起，自动沿用条目真实溯源）；`--text` 换入用户自拟新句（默认 `USER_SEED` 并锁定）。换句后立即重跑 `form/check.py` + `form/lint.py`，返回 `feedback`：合谱状态、待辨读/错误数、实词重字与提示数、禁字禁词命中、句长是否变化。体检不合不会丢弃用户选择，只如实反馈。

### 4. 诗云共创卡片（`render`）

```powershell
python -X utf8 poetry-cloud/cli.py cloud render --state poetry-cloud/state-3.json --out poetry-cloud/card.md
```

`render_cloud_card` 输出 Markdown 四段：① 收敛终稿（逐句 `[用户原句]/[古句原引]/[化用骨架]/[衍生新句]` 溯源 + `check.py`/`lint.py` 体检摘要）；② T1/T2/T3 三路线初稿对照与筛选漏斗（理论组合数 → 可达 → 束内评估 → 硬筛通过 → 互异初稿）；③ 局部演化谱系（每轮针对哪句引爆、是否晋升、被拦截的退化改稿）；④ 逐句位 Top 3–5 精品句云抽屉（编号可直接用于 `cloud swap --drawer-index`）。

### 5. 测试

```powershell
python -X utf8 -B -m unittest discover -s poetry-cloud -p "test_cloud_*.py" -v
python -X utf8 -B -m unittest poetry-cloud.test_poetry_cloud.Contracts -v
```

`test_cloud_*.py` 实测 **43/43 通过**（`test_cloud_miner` 19、`test_cloud_assembler` 12、`test_cloud_evolve` 12）；`test_poetry_cloud.Contracts` **14/14 通过**，原有 `cento/lianzi/lineage/tournament` 契约零回归。`test_cloud_evolve` 覆盖：miner → pool → assembler 全链、`exact` 用户种子拒绝改写、硬筛淘汰与理由、盲包匿名性、晋升成功、退化改稿被 `elite_guard` 拦下、两轮演化共用同一谱系、抽屉/自拟换句与实时体检、卡片四段渲染，以及 `cli.py cloud` 六个子命令全部实跑。

## 验证与演示

```powershell
python -X utf8 -m unittest discover -s poetry-cloud -v
```

v0.4 时期 `test_poetry_cloud.py` 的 26 项测试已全部保留并通过；v1.0 的素材云、拼装与引爆单测见上一节（`test_cloud_*.py` 43/43）。v0.3 已覆盖：

- `form/patterns.json` 全部 22 种词牌解析、`临江仙/贺铸体` 实搜、繁简标题键；
- `--exclude-title` + `明月松間照` 零重字集句（锁定句保留、同诗其余句排除）及简体标题排除繁体《楓橋夜泊》；
- 季节/昼夜冲突判定、单句豁免、cues/锁定句豁免与 `--allow-season-conflict` 元数据；
- `lianzi` `mining_hint` 的熟搭配/新颖搭配命中、数据库缺失为 `null`、`--no-mining-hint`；
- `tournament` `prepare` 确定性匿名化、硬校验淘汰、`finalize` 精英保留、“改稿未赢初稿则初稿胜出”、双评委一致率、古风歌行与谱系追加。

v0.4 新增覆盖：

- **跨场景脱节词过滤**：秋山夜泉 cues 下 `晚水獨芙蓉` 被识别为“水鄉荷塘”脱节句，`春風桃李花/荷花池塘/牡丹花下/海棠春睡` 等夏春花卉与 `將軍夜引弓/烽火照西京/金鑾殿上人` 等边塞朝堂词被剪除；`--cues '荷,水,秋'` 时“水鄉荷塘”进入主题域自动豁免；单句“秋荷”沿用原文并用豁免；无 cues/locks 时不误剪。
- **末句连贯审计与开关**：`coherence_audit` 含 `theme_categories`、`theme_domains`、`line_categories`、`line_domains`、`closing_line_connected`、`closing_line_support`、`off_topic_terms_in_poem`、`filtered_off_topic_candidates`；断尾静物 `書卷茶甌` 被判不承接；默认开启时 `enabled/active=true` 且剪枝数 > 0，`--no-coherence-filter` 后 `enabled/active=false`、剪枝数 0，第五维与剪枝一起关闭。
- **真实语料 Top-8 实测**：`--form 五绝 --lock '1:明月松間照' --exclude-title 山居秋暝 --cues '秋,山,夜,泉,獨' --top-k 8` 返回 8 首真实原句集句，全部零跨句重字、无平仄/押韵放宽；每首末句 `closing_line_connected=true`、`off_topic_terms_in_poem=[]`；任意两首第 2/3/4 句最多共用一句；`晚水獨芙蓉` 不再出现。

共享校验器新增繁简回退读音后，《楓橋夜泊》首句在严格平仄下不再合原谱，原七绝锁定测试相应改用同诗合律句“夜半鐘聲到客船”；其余原有断言保持不变。少量合成适配器数据只用于独立单测，不写入真实语料演示。

真实语料测试核对分句 ID、原文、整篇复核、锁定句、叠句、22 词牌、韵部与作者过滤，以及炼字证据、统计提示和谱系父子关系。完整测试通过后写入 `poetry-cloud/demo_outputs.json`，每次搜索/炼字的实际耗时保存在 `elapsed_seconds`；失败运行不覆盖已有可用演示。本轮指定命令 `python -X utf8 -B -m unittest discover -s poetry-cloud -v` 实测 **26/26 通过，耗时 234.583 秒**；演示文件包含 32 组集句搜索和 5 组炼字结果。

默认五绝（`--cues '秋,月,舟,歸'`，无额外束宽参数）的首个结果：

```text
孤舟泛渺茫
多谢客携觞
置酒浣愁疾
清秋菡萏芳
```

该结果 `repeated_non_repeat_chars={}`、`repeat_relaxation_used=false`、`reading_review_used=false`，整篇复核为“所检项符合”，四句均带回库核验过的真实出处（顧逢《月夜泛舟》、郭应祥《菩萨蛮》、朱松《次韻希旦喜雨》、韓琦《長安府舍十詠 池亭》）。“清秋菡萏芳”单句本身并用“秋令”与“水鄉荷塘”，属于原句既有写法，按单句豁免保留；若换成无秋令语境的“晚水獨芙蓉”，则会被 v0.4 剪除。

锁定“明月松間照”并排除《山居秋暝》的一个实测结果（`--exclude-title 山居秋暝`，默认重字上限 1）：

```text
明月松間照
有年端可期
昨朝交末伏
泉石是新知
```

锁定句保留；其余三句分别出自《是夕雨大作復呈潘提舉》《六月二十四日秋夜書》《趙季茂通判惠詩走筆奉和十篇 其一》，无《山居秋暝》其余诗句，`repeated_non_repeat_chars={}`，整篇为“待人工辨读”（锁定句“間”等字需按韵书辨读）。

### v0.4 指定实测：明月松間照 × 秋山夜泉獨行 Top-3

`--form 五绝 --lock '1:明月松間照' --exclude-title 山居秋暝 --cues '秋,山,夜,泉,獨' --top-k 8`（默认束宽 24）实测约 2 秒返回 8 首，全部零跨句重字；锁定句“間”等字按韵书需辨读，整篇标注“待人工辨读”，但所选谱式无错误、未放宽平仄押韵。`pruned_candidates=126`，`晚水獨芙蓉` 不再出现。Top-3：

```text
明月松間照        王維《山居秋暝》（锁定）
林高撼翠寒        陳謙《華盖山》
秋山僧冷病        韋應物《寄釋子良史酒》
枝瘦夜光蟠        魏了翁《和范少才詠雪 其一》
──
明月松間照        王維《山居秋暝》（锁定）
秋山起暮鐘        韋應物《淮上即事寄廣陵親故》
寒泉初夜後        常察《十玄談（幷序） 搜玄吟》
獨坐大雄峰        釋印肅《金剛隨機無盡頌 結實分主 其八》
──
明月松間照        王維《山居秋暝》（锁定）
清風日夜高        元稹《西齋小松二首 二》
碧雲生暮景        釋元肇《潤雲》
秋露滿蓬蒿        錢起《秋夜寄袁中丞王員外》
```

三首的 `closing_line_connected` 均为 `true`，末句承接类别分别为 `夜月/植物草木`、`地理山水/山林泉石/獨行羈旅`、`天文天象/秋令`；8 首中任意两首的第 2/3/4 句最多共用一句，方便上层智能体或创作者直接做意境裁决。完整 8 首与审计字段见 `demo_outputs.json`。

锦标赛自测摘要：3 个候选（D1_clean、D2_gated、R1_surgical）全部通过五绝硬校验，生成 3 场匿名对决；单评委让 R1 全胜时 `winner_id=R1_surgical, revision_beat_initial=true`；让 R1 与 D1 打平、仅胜 D2 时 `winner_id=D1_clean, revision_beat_initial=false`，精英保留生效。双份相同裁决的 `inter_reviewer_agreement=1.0`；谱系追加 3 个候选节点 + 1 个 `select` 节点。

Windows 当前执行环境中，曾出现顶层启动 Python 时 SQLite 报 `unable to open database file`，而由标准库子进程执行相同测试命令可正常只读打开。遇到相同情况可从 Python 的 `subprocess.run` 启动上述原命令；不复制数据库、不更改连接权限。所有模块仅依赖标准库。
