# 文心工程接续入口

把本目录作为 Magpie 或其他本地客户端的工作目录。可直接给新会话这段话：

> 继续「文心」工程。先读当前目录的 HANDOFF.md、README.md、corpus/coverage.json 和 manifests 内的 Notion 回执。创作时加载 .agents/skills/compose-wenxin/SKILL.md。以实际数据库和回执核实状态；已有批次只查重，缺项才补写。如这次只要求找素材，到逐句出处、版本和句位就停。

## 离线恢复完整大库

完整版交付包在项目根附有 `verified-corpus.tar.xz`。解开外层 ZIP 后，在含本文件的目录执行以下命令。原始 JSON 还原到 `corpus/cache`，程序核验固定版本的每个文件，再构建 SQLite 和逐句索引。

```powershell
tar -xf verified-corpus.tar.xz
python -X utf8 corpus/corpus.py build --require-complete --report corpus/coverage.json
python -X utf8 concordance/index.py build
python -X utf8 concordance/index.py status --check-current
```

已有数据库的本机可直接运行 `python -X utf8 corpus/corpus.py query --author 李煜 --limit 3`。轻量技能自带的选本数据库可以直接查询。只使用 Notion 时先看[五个摘句的原句与诗境](https://app.notion.com/p/4272910a146c815c933becd1976d7f37)。

任何能读取此目录的客户端，从这个文件接手。入口可随整个 wenxin 目录移动；下列路径均以本文件所在目录为起点。

## 2026-11-30 创作检索与拆解

从技能目录运行 `python -X utf8 scripts/find.py route "同一个动作 前后换义" --limit 3`，再用 `work P01a` 读原篇、`study P01` 比较两种处理。41 条问题索引覆盖原有 29 张知识卡和新增 12 组对读。三路检索实测与盲评见[第三轮研究记录](experiments/craft3/results.md)。Notion 的执行手册可进入同一批双篇卡。

## 创作与检索

- [项目级创作技能](.agents/skills/compose-wenxin/SKILL.md) 包含离线检索和形式工具。支持项目技能发现的客户端应打开 wenxin 作为项目根；其他客户端直接读取该文件并照工具说明调用。
- [同一技能的 Notion 手册](https://app.notion.com/p/4252910a146c81619a9fff5fcbdb2149)和[文心知识库](https://app.notion.com/p/4252910a146c8173a989f63143b4e6f7)可独立用于只有聊天和 Notion 的环境。
- [两份选本](research/README.md)共646条；按原文件逐字查，不同底本保留。查询结果须连同上下文判断。每条来源记录都有可追踪位置。
- [十组细读](poetics/comparative.md)、[六书案例](poetics/six-books.jsonl)、[主题实验](topics/README.md)及[匿名评阅](experiments/blind-review.md)记录文学判断和反例。
- 形式校验以 [所收体式](form/README.md) 为限。个人作品的旧稿与新稿请回到作者原档，不用实验稿替换。

## 恢复工程

先读 manifests 下的各批 Notion 回执。以 Notes、定位信息或内容哈希查存在性，再考虑写入。遇到写操作超时先读回。文心没有使用 DevSpace，也没有部署定时工作。
先检查 corpus 目录的使用说明、分片清单、实际 DB 及其报告。上游版本固定为 b8594f81a89752241442f2ce267d6f66f96704ee，目标分片335个。总规模须用数据库计数，本说明中的分片总数不代表某一批次实际已下载。
从项目根执行：

```powershell
python -X utf8 integrations/build_skill.py --check
python -X utf8 poetics/check_comparative.py
python -X utf8 -m unittest discover -s form
python -X utf8 -m unittest discover -s integrations
```

重点核对正文、声韵和题面约束。第一轮四题两组各有两项获优。第二轮按题内取材口径，文心组两项优选，基线一项；见[第二轮对照](experiments/holdout2-results.md)。最新一条限定原文筛选的规则仍待新的盲评。若更换客户端，打开同一项目目录并先读本文、实际回执和工作树，再选取待办。
