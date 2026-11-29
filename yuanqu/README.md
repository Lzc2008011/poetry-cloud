# 元曲公开电子录文

[yuanqu.json](yuanqu.json) 保存 chinese-poetry 固定提交中的完整[元曲数据文件](https://github.com/chinese-poetry/chinese-poetry/blob/b8594f81a89752241442f2ce267d6f66f96704ee/%E5%85%83%E6%9B%B2/yuanqu.json)。文件共 4,188,599 字节，逐字节符合上游 Git blob `e1690a9bab29c86f67733d56d064f28e53b301c8`。 [来源清单](source.json) 记录固定提交、上游路径、Git blob 指纹、SHA-256 和实得篇数。 [上游许可](../corpus/LICENSE.chinese-poetry)。

共有 11,057 条上游记录及 233 个不同作者标签。按作者、题名及原始段落数组严格去重后有 11,049 条。部分记录是杂剧内的单个曲段，同一剧名会在不同曲牌下出现。引用时记录题名、作者和从 0 起算的原始数组下标，例如上游第 0 条是关汉卿《诈妮子调风月・仙吕/点绛唇》。电子录文字形、分段与标签照原文件保留，引用时可另据纸本核字。

本目录单独保存，既有[其他时期语料](../other-periods/README.md)沿用其独立的覆盖口径。

## 离线检索

在项目根目录运行，使用 Python 3 标准库。程序先核对底本的字节数与 SHA-256，再按源序返回结果。

```powershell
python yuanqu/lookup.py --author 马致远 --title 秋思 --tune 天净沙
python yuanqu/lookup.py --play 窦娥冤 --tune 耍孩儿 --context 1
python yuanqu/lookup.py --text "枯藤老树昏鸦" --context 0
python yuanqu/lookup.py --index 7618 --text "兴，百姓苦" --context 0 --json
```

- `--title`、`--tune`、`--play` 都在完整的源 `title` 字段里查，重复输入取交集。个别剧名嵌在源 `author` 字段，如《宦门子弟错立身》，可用 `--author 错立身`。这些字段是检索线索，体裁需要结合上下文和版本判断。
- `--text` 在每个源段内作精确字面匹配，保持原字形、空格和标点。人读输出的 `*` 指明命中段，JSON 给出从 0 起的段下标。每个命中保留完整源正文。
- `--index` 是从 0 起的原始数组下标。`--context` 默认展示前后各一条源记录，跨过作品边界时也会照原序显示。`--limit` 默认 5，设为 0 可只看总数。`--offset` 可翻页。`--json` 附完整版本清单、命中与源邻条。
- 相同正文可能有多个作者标签，同一源记录可能连录数篇，同一杂剧可能拆成多条。引用时写明源下标，必要时加段下标或截取边界。

实测首条示例定位 7467，第二条定位 10392 并返回 10391、10393，第三条并列返回 7467 与 10505，第四条定位 7618 的第 39 段（从 0 起）。

[宋词与元曲的收句比较](closing-comparison.md)提供可回查的创作参考及其适用边界。
