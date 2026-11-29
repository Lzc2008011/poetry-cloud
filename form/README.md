# 文心 · 离线格律与集句句位

Python 3.10 及以上，标准库即可。从文心目录运行以下命令。诗词文件使用 UTF-8，只放正文，以逗号、句号、问号或换行表示句读。

```powershell
python -X utf8 -B form/check.py book
python -X utf8 -B form/check.py lookup 平水韵 一行重
python -X utf8 -B form/check.py check 五绝 正文.txt
python -X utf8 -B form/check.py check 如梦令/后唐庄宗体 正文.txt --readings 读音.json
python -X utf8 -B form/check.py slot 五绝 仄起首句不入韵 2 候选.json --rhyme 十一尤
python -X utf8 -B -m unittest discover -s form -v
```

| 命令 | 结果 |
|---|---|
| `book` | 近体五绝、七绝、五律、七律各四种格式，含 6 种具体词体及出处 |
| `lookup` | 展示字在所选韵书的候选，平水韵保留上平、下平、上、去、入及原韵目 |
| `check` | 分谱式列出句数、字数、平仄、共韵、词体叠句或换韵线索 |
| `slot` | 按具体句位与可选指定韵部初筛原句，保留证据字段，供成篇后二次校验 |

整首检查返回 JSON 和退出码。0 表示「所检项符合」，1 为「不合所选谱」，2 为「待人工辨读」，3 为参数、正文或文件错误。适用的各个格局一并返回。多音取法只在影响约束时报警。未收字列入待核。人工裁定以句:字（从 1 起算）为键，值是韵书确有的声调及韵部，并附语境证据。程序验证候选资格和证据字段，证据的内容由创作者复核。

```json
{
  "2:2": {"tone": "下平声", "group": "七阳", "evidence": "杜甫《绝句》一行白鹭，行指行列。"}
}
```

集句候选须有原句、作者、题名、来源，可带版本、朝代、篇内句位和上下文等附加字段。来源字段原样保留，原典核对由语料检索和人工复校完成。

```json
[
  {"line": "黄河入海流", "author": "王之涣", "title": "登鹳雀楼", "source": "https://zh.wikisource.org/wiki/登鸛雀樓"}
]
```

## 校验口径

- 平水韵用于近体，四套起法分别推及五绝、七绝、五律、七律。五言仄平脚保留孤平自救，平平平仄仄加入特定拗句，七言对应扩展。跨句拗救、首句借邻韵、古绝、仄韵近体、对仗的词性和语义另作人工判断。近体校验以王力《诗词格律》常格为底。[王力《诗词格律》](https://www.gongfa.com/wanglishilv.htm)
- 词体明确到作者或版本。每组韵位按《词林正韵》、预期平仄及交集校验，仄韵中的入声保持原调和独立韵部。《菩萨蛮》有换韵槽，前后片同一合并韵部时报告待考。钦谱署李白的范例前后片仄韵均落词林第十七部，机器看到的合部不足以否定范例中的换韵。《如梦令·腊半雪梅初绽》范例「嫩」在第六部，其余韵脚在第七部。该测试保留字声、谱式与统一采用《词林正韵》复查的差异。典范文本的异读、异文、宋人以入作平和通押均应记录在审稿说明。[如梦令钦谱](https://sou-yun.cn/QueryCiTune.aspx?id=57) · [菩萨蛮钦谱](https://sou-yun.cn/QueryCiTune.aspx?id=105)
- 字表来自 Charles 闵 `chinese_word_rhyme` 固定提交 `ff0e9c1`，按汉字保留读音集合、去本组重复，并统一入声组名。平水 106 部、词林 19 部仍有单字漏收、繁简差异和非主流读法。当前按原字查，无一般性自动简繁映射。新增平水上声三讲（原表缺整组）和词林第十三部平声「沉」依据可核查韵目。上游声明见同目录 `UPSTREAM-MIT.txt`。[平水上游](https://github.com/charlesix59/chinese_word_rhyme/blob/ff0e9c1/data/Pingshui_Rhyme.json) · [词林上游](https://github.com/charlesix59/chinese_word_rhyme/blob/ff0e9c1/data/Cilin_Rhyme.json) · [三讲](https://sou-yun.cn/QR.aspx?ct=%E8%AE%B2) · [十三部](https://sou-yun.cn/QR.aspx?c=%E6%B7%B1&ci=24&ct=%E4%BE%B5&qtype=1)

核对的古诗词包括王之涣《登鹳雀楼》、杜甫《绝句》《春望》、李清照和后唐庄宗《如梦令》、白居易《忆江南》、张志和《渔歌子》及钦谱署李白《菩萨蛮》。回归包含错韵、读音无效、漏字、入声、词体叠句和合部换韵。
