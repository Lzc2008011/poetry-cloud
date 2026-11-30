# 文心

文心提供古典诗词的选本检索、宋词精读、格律校验和原句回查。详细交接与恢复步骤见 [HANDOFF.md](HANDOFF.md)。

- [文心便携入口](.agents/skills/compose-wenxin/SKILL.md) 及[离线命令](.agents/skills/compose-wenxin/references/tools.md)附 646 条选本、原有十组对读、七家各四首精读，以及按写作问题检索的十二组双篇实验。用 Python 3.10+ 从下列命令开始，或复制整个 `compose-wenxin` 目录，在副本中运行 `scripts/find.py`。
- [公开语料](corpus/README.md)提供扩展篇目、分片版本和异文标记查询。 [原句索引](concordance/index.py)提供逐句检索和格律句位筛选。
- [十组对读](poetics/comparative.md)、[宋词七家](ci-studies/README.md)和[格律说明](form/README.md)记录文本依据、用法与校核口径。
- [完整数据对账](corpus/coverage.json)记录335个已校验分片、332,905条来源记录及332,867条不同录文。逐句索引有3,009,573条可检分句。[全库统计](large-study/README.md)和[元曲原文检索](yuanqu/README.md)均可离线复跑。元曲11,057条，包含杂剧曲段。
- [行间文心知识库](https://app.notion.com/p/4252910a146c8173a989f63143b4e6f7)可直接用于创作。三个入库批次合计162个来源单元、3,483个原文来源位置，见各批回执。旧选本与新选本可能有同文。

在本目录运行：

```powershell
python -X utf8 -B .agents/skills/compose-wenxin/scripts/find.py comparative wx-compare-01
python -X utf8 -B .agents/skills/compose-wenxin/scripts/find.py ci --author 姜夔
python -X utf8 -B .agents/skills/compose-wenxin/scripts/find.py corpus query --author 李白 --limit 3
python -X utf8 -B .agents/skills/compose-wenxin/scripts/find.py concordance search --query 明月 --chars 5 --limit 3
```
