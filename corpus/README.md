# 文心公开诗词语料

`wenxin.sqlite3` 是可续建的 SQLite。当前覆盖以 `coverage.json` 和库内 `shards` 表为准。宋诗、唐诗和宋词分别按上游分片统计，篇数来自实际入库记录。分片命名中的数字是上游切分名，不能用于推算篇数。

数据来自 [chinese-poetry/chinese-poetry](https://github.com/chinese-poetry/chinese-poetry/tree/b8594f81a89752241442f2ce267d6f66f96704ee)，固定提交 `b8594f81a89752241442f2ce267d6f66f96704ee`。`public-shards.json` 列出该提交本批纳入的 `poet.tang.*.json`、`poet.song.*.json` 和 `ci.song.*.json`。这是电子录文，引用时请核对对应作品的纸本或可校勘底本。上游目录「全唐诗」同时包含宋诗分片，时代与体裁依据分片文件名前缀记录。

## 查询

运行环境为 Python 3.10 或更新版本，脚本只依赖标准库。以下命令从本目录执行。查询输出为 UTF-8 JSONL，字面匹配原始繁简字形。

```powershell
python corpus.py query --author "李白" --limit 3
python corpus.py query --genre "词" --title "風波" --limit 3
python corpus.py query --text "明月" --marked --limit 3
python corpus.py status --report coverage.json
```

- `records` 提供与 `../research/run_study.py` 兼容的作品视图。每条结果回溯至原始分片、从 0 开始的记录序号、Git blob SHA 与固定提交 URL。
- `works` 按时代、体裁、题名或词牌、作者、序文和正文数组严格去重。繁简、标点、分段、缺文及异字均保留在原字段，并会产生不同的文本指纹。一个文本的多个底稿位置全部保留在 `occurrences`，上游标签和 ID 等存于 `extra_json`。研究时若改按上游记录计数，可连接 `occurrences`、`shards` 与 `works`。
- `variant_markers_json` 记录原题、原文或序文里的“一作”“又作”“別本”等提示词。逐条校读后才能确认其是否为异文。`variant_candidates` 仅列诗中同一时代、同一作者、同一题名的不同文本，可能是同题多首。词牌复用频繁，词牌相同的录文按各自文本留存。
- `shards` 逐项记录下载清单、大小、Git blob SHA、固定提交 URL、导入状态、校验后的 SHA-256 和篇数。运输件如多一枚 LF，仅在去除后精确匹配预期长度和 Git blob SHA 时接受。当前缺项见 `coverage.json` 的 `missing_or_invalid`。

## 续建与复现

```powershell
python corpus.py fetch --jobs 6
python corpus.py build --report coverage.json
python corpus.py status --require-complete
```

`fetch` 下载至同目录 `cache`，逐件校验后发布，并跳过校验通过的存量。网络失败后可重跑。`build` 每个分片单独提交事务，已载入的分片会跳过。有现成分片时，可用重复的全局 `--input` 提供多个目录。

```powershell
python corpus.py --input ../../work/shard-transport --input ../../work/ci-transport build --report coverage.json
python ../research/run_study.py wenxin.sqlite3 --output ../research/results-public
```

新建数据库可用全局 `--db <路径>`。若网络受限，可以在其他环境按同一清单获取上游原始分片，原名保存后用 `--input` 指向该目录。报告中的缺失与不合格分片有可复核的完整路径与 SHA。加上 `--require-complete` 可让 `build` 或 `status` 在覆盖不足时返回退出码 1。
