# round4/mining — 全库文学挖掘与只读查询

本目录只做一件事：把 `corpus/wenxin.sqlite3` 全量唐宋语料做**一遍**可复核的字面统计，产出 `wenxin_knowledge.sqlite3`，再用 `query.py` 做只读查询。所有结果都是**统计线索**，不是审美结论。

```
mine_corpus.py            单遍挖掘脚本（只读源库，重建知识库与 TSV）
wenxin_knowledge.sqlite3  知识库（mine_corpus.py 的唯一写入目标；query.py 只读）
query.py                  只读查询 CLI，4 个子命令
test_mining.py            挖掘算法与全量成果验收（13 项）
test_query.py             真实知识库 + 真实源库的查询验收（18 项）
manifest.json             本次挖掘的参数、口径与计数快照
summary.md                挖掘简报与 5 条可复核线索
*.tsv                     6 张成果表的完整导出，便于人工核对
imagery_lexicon.json      537 个意象概念及显式异体别名
build_lexicon.py          词表构建辅助脚本
```

## 1. mine_corpus.py

- 输入：`../../corpus/wenxin.sqlite3` 的 `works(fingerprint, dynasty, genre, title, author, body)`，共 **332,867 篇**、**3,032,670 个分句**。
- 单遍流式扫描（约 20 秒），标准库实现，固定随机种子 `20261130`，结果可复现。
- 只读打开源库（`mode=ro&immutable=1`，失败时退回 `mode=ro`，并设 `PRAGMA query_only=ON`），从不写源库。
- 输出先写到同目录临时文件，成功后原子替换，避免失败重建毁掉上一版成果。
- 运行：`python -X utf8 -B round4/mining/mine_corpus.py`

分句规则：按 `，。！？；、,!?;\n\r` 切分；分句不等于完整诗行。体裁近似分类只看分句数与每句汉字数（五绝/七绝/五律/七律），词统一归“宋词”，未核声律。

## 2. wenxin_knowledge.sqlite3 表结构

| 表 | 行数 | 关键字段 | 用途 |
|---|---:|---|---|
| `imagery_stats` | 537 | `concept_id, imagery, category, hit_works, total_occurrences, tang/song_*_hits, *_per_10000, opening/middle/ending_ratio, top_authors_json` | 每个意象的覆盖率、句位分布、Top5 作者 |
| `cooccurrence_pairs` | 19,490 | `window(clause/work), relation(imagery_imagery/imagery_verb), a_id, a, b_id, b, support, marginal_a, marginal_b, window_count, p_b_given_a, p_a_given_b, pmi, npmi` | 共现对及关联度量 |
| `novel_collocations` | 92 | `window, a_id, a, b_id, b, support, author_count, npmi, examples_json` | 同分句新颖意象对候选 |
| `expression_candidates` | 2,400 | `approximate_form, role, pivot, clause_index, clause_count, relative_position, sentence, author, title, fingerprint, dynasty, genre` | 起句/结句/枢纽句分层蓄水池样本 |
| `expression_distribution` | 203 | `approximate_form, role, pivot, position, count, denominator, proportion` | 全量句位计数 |
| `author_profiles` | 50 | `author, aliases_json, observed_names_json, work_count, genre/form_distribution_json, top_imagery_json, distinctive_collocations_json, representative_examples_json` | 50 位名家画像 |
| `metadata` | 1 | `key, value_json` | `manifest`：计数、参数、口径、5 条线索 |

核心口径（与 `manifest.json.definitions` 一致）：

- `support`：包含两个类型的窗口数，每个窗口最多计一次。
- `P(B|A) = support / marginal_a`。
- `PMI = log2(support × window_count / (marginal_a × marginal_b))`。
- `NPMI = PMI / (-log2(support / window_count))`。
- `novel_collocations` 的筛选：同分句意象对、`support 5–25`、`author_count ≥ 4`、`npmi ≥ 0.25`；“新颖”只是候选标签，未查前代用例。
- 句位为**出现次数**加权（非命中篇数）：首分句 opening、末分句 ending、其余 middle；单分句残篇只计 opening。

## 3. query.py 四个子命令

```bash
python -X utf8 -B round4/mining/query.py cliche  --text "秋风萧瑟月明时，独倚阑干断肠悲" [--limit 5]
python -X utf8 -B round4/mining/query.py author  --name 杜甫 [--imagery 舟] [--limit 5]
python -X utf8 -B round4/mining/query.py pivot   --form 七绝 [--word 却] [--role pivot|opening|ending] [--limit 5]
python -X utf8 -B round4/mining/query.py imagery --term 海棠
```

输出为单行 UTF-8 JSON：`{command, layer, data, elapsed_seconds}`；参数错误返回 `{"error": ...}` 与退出码 2。连接始终只读（`mode=ro&immutable=1`，失败退回 `mode=ro`，`PRAGMA query_only=ON`），正常查询不建索引、不写库；仅 `imagery` 在库内证据不足时，按组有界（每组最多 3,000 篇）只读源库补证，不做全库扫描。

### `cliche` — 草稿熟套提醒

- 左起最长非重叠匹配意象与显式动词，保留输入原文与字符偏移（`start/end/surface`）。
- 同一分句内 `support ≥ 100` 的共现对进入 `warnings`，附 `draft_clause_indices`。
- `recommendations`：先查 `novel_collocations`，再用 `cooccurrence_pairs`（`support 15–99`、`npmi > 0`）补查；每个搭配至少要有 **2 位真实作者**的原句佐证。
- 字段 `source` / `source_table` 标明来源表：`novel_collocations` 或 `cooccurrence_pairs`。

### `author` — 名家画像

- 在 50 家档案中按显式别名精确解析（简体“苏轼”可命中档案“蘇軾”）。
- `--imagery` 可按意象过滤；词表无该词时按别名子串扩展（如“舟”展开到扁舟/孤舟等），并回显 `matched_imagery`。
- 返回 `work_count`、体裁/诗体分布、Top 意象（log-odds 提升度及原句）、独特搭配、代表例句与表达候选。
- `coverage_note` 明确：篇数为源库录文数；特征与搭配只筛档案已保存的 Top15；句例为蓄水池样本，空结果不等于全库无此用法。

### `pivot` — 枢纽词/起结句分布

- `--role pivot`：按诗体 × 枢纽词给出 opening/middle/ending 的计数与比例，分母为**该诗体中该枢纽词的出现次数**。
- `--role opening|ending`：分母为**该诗体全部录文数**；起结句统计没有词项维度，因此 `--word` 只允许与 `pivot` 同用，否则报错而不是假装筛过。
- 枢纽词只是字面线索（忽、却、犹、空、独……），不能自动认定发生了转折。

### `imagery` — 单意象画像

- 返回覆盖率（唐诗/宋诗/宋词每万篇）、句位比例（三者相加为 1）、Top5 作者、Top5 共现对，以及 `novel_collocations`。
- **回退逻辑**：先返回 `novel_collocations` 命中，再用 `cooccurrence_pairs`（`support 15–99`、`npmi > 0`）补查去重；若 `novel_collocations` 无命中（例如未被 Top 92 收录的 `海棠`，concept 159），则只走 `cooccurrence_pairs` 回退，并要求至少 **2 位真实作者**的原句佐证（搭配的任一端点命中该意象均可）。结果按 NPMI、support 排序。
- 知识库为压缩样本，个别意象（如 `海棠`）在库内只有一条真实句证，无法凑足两位作者。此时 `query.py` 会**只读**打开 `corpus/wenxin.sqlite3`，按 `宋词 → 唐诗 → 宋诗` 逐组检索（每组最多 3,000 篇），一旦至少 2 个候选搭配凑够 2 位不同作者即停止。
- 这类结果的字段会明确标注：`source`/`source_table = cooccurrence_pairs`、`author_count_lower_bound`、`author_count_scope = source_corpus_lookup`。每条 `examples` 都带 `author/title/fingerprint/sentence`，可用 `fingerprint` 回源核对；**绝不合成或编造句证**。
- CLI 固定返回 5 条 `novel_collocations`；通过 Python API `engine.query('imagery', term=..., limit=N)` 可调整。

## 4. 分层与解释边界（`layer = "STATISTICAL_HINT"`）

- 库内每行都带来源层（`DESCRIPTIVE_STATISTICS`、`DESCRIPTIVE_ASSOCIATION`、`CANDIDATE_EXTRACTION`、`DESCRIPTIVE_AUTHOR_PROFILE`），查询结果统一标为 `STATISTICAL_HINT`。
- **高频不等于错误，低频或高凝聚也不等于艺术新颖。** PMI/NPMI、log-odds、作者提升度都只是线索，最终仍需文学精读。
- 匹配为字面匹配；只合并词表显式给出的繁简/异体（如 風/风），不做全局繁简转换，也不把同义意象（如玉兔/玉蟾）强行等同。
- 未消歧：实景、专名、典故、曲牌、比喻、否定与引用都按字面计；单字意象（月、酒等）尤其有歧义；动词可能落在名词或专名内部。
- 语料规模不均（宋诗 254,218 / 唐诗 57,603 / 宋词 21,046），作者 log-odds 受时代、体裁、存诗量影响。
- 源库自身的去重与文本质量未重新校勘；332,867 是独立 fingerprint 录文数，不等于历史实际创作总量。

## 5. 测试

```bash
python -X utf8 -B -m unittest discover -s round4/mining -p "test_query.py" -v   # 18/18
python -X utf8 -B -m unittest discover -s round4/mining -p "test_mining.py" -v  # 13/13
```

查询测试同时打开知识库与源库：所有例句都要能按 `fingerprint` 回到源库对应 `(author, title)`，且 `sentence` 必须是该篇正文的一个分句。
