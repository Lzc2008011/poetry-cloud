# 文心工程 · 诗词工具与研究复用矩阵

核对日期为 2026 年 11 月 27 日。判断对应实际检查的上游文档、许可文件、数据或论文。论文许可、代码许可、训练权重与语料再分发适用的条款需要分别查验。

| 候选 | 能力与适用位置 | 许可证据 | 本期结果 |
|---|---|---|---|
| [chinese_word_rhyme](https://github.com/charlesix59/chinese_word_rhyme/tree/ff0e9c1) | 平水韵及词林正韵字表，保留多归属 | 固定提交 MIT；保留原版权声明 | **接入实测**。读取两张原表，按声调、韵部保留字表。复核并补上三讲及「沉」 |
| [倚声 Yisheng 0.2.3](https://mooncakes.io/docs/DWS-ai-nb/yisheng@0.2.3) | MoonBit，近体格校验、词牌和韵脚配置。可为更多词体提供后续数据入口 | 发布页声明代码 Apache-2.0、韵书 MIT，数据追溯同一上游 | 查阅。其多读音存在一个合格即通过，文心对实质性歧义返回待核。发布页说明每牌最多二体 |
| [凑韵 couyun](https://github.com/hulbji/couyun) | Python 图形应用，诗、词、查字；支持钦谱与龙谱，多音和未知字另标 | 代码仓 MIT；第三方谱和韵书按来源另查 | 查阅。优先作人工交叉复核候选 |
| [COPE](https://github.com/LingDong-/cope) | 诗词韵书编辑器，界面和写作辅助可参考 | 根目录 LICENSE 查询未确认 | 查阅。保留链接，未导入 |
| [SongCiApp](https://github.com/chienmy/SongCiApp) | 宋词辅助、自动校验及词语提示；多音由人工决定 | README 同时声明 GPL-3.0 和禁止比赛、商业使用，另有来源数据 | 查阅。用途条款明晰前保持外部参考 |
| [Wscats/poetry-skills](https://github.com/Wscats/poetry-skills) | 提示词式生成和检索流程，依靠 chinese-poetry 大库 | GitHub 根 LICENSE 为 MIT；ClawHub 单独分发版本有 MIT-0 标识 | 查阅。可以借鉴任务拆分，格律由规则层独立检验 |
| [THUNLP Datasets](https://github.com/THUNLP-AIPoet/Datasets) · [九歌论文](https://aclanthology.org/P19-3005/) | THU-CCPC 提供带作者、朝代、题名和关键词的古绝句集，可建有元数据的检索备选 | CCPC 页面有署引要求，未确认根 LICENSE 或数据再分发条款 | 查阅。保留语料对照价值 |
| [MixPoet](https://github.com/THUNLP-AIPoet/MixPoet) | AAAI 2020 可控混合潜空间，风格控制/关键词生成参考 | 未确认代码和权重再分发许可 | 查阅。用于设计风格维度 |
| [BERT-CCPoem](https://github.com/THUNLP-AIPoet/BERT-CCPoem) | 句向量，适合拓展意象相近原诗句或对比语义排序 | README 有软件与论文署引措辞，代码、权重许可仍需核实 | 查阅。待获得许可后，与字面检索用同一批逐条出处做对照 |
| [PoetryMTEB](https://huggingface.co/PoetryMTEB) | 古诗检索、分类、双语句对等嵌入评测 | 子库各自许可。部分 CC BY 4.0、赏析 CC BY-NC 4.0，双语对照数据受限 | 查阅。[检索子集](https://huggingface.co/datasets/PoetryMTEB/ClassicalPoetryRetrieval) · [受限双语数据](https://huggingface.co/datasets/PoetryMTEB/ClassicalPoetryBitextMining) |
| [CCPD 原库](https://github.com/yuting-wei/CCPD) · [PoetryMTEB 版](https://huggingface.co/datasets/PoetryMTEB/CCPD) | 主题与情感多标签联合分类，可为意象检索重排做补充 | PoetryMTEB 版标 CC BY 4.0 并指向上游论文，原库根 LICENSE 未确认 | 查阅。适合带标签的研究对照 |
| [Poka](https://github.com/yuting-wei/Poka) | CCPD 论文模型，主题与情感识别 | 仓库代码 MIT，模型权重和语料另查 | 查阅。主题标签可提建议，需保留作者语义判断 |
| [PoemMining](https://github.com/liuhuanyong/PoemMining) | 聚合古诗文网站语料，用于意象、人物和地点探索 | 仓库根 LICENSE 未确认，所爬现代资料需逐项确认 | 查阅。记录方法和候选出处 |
| [Jiayan](https://github.com/jiaeyan/Jiayan) | 文言断句、分词、词性标注和标点，可辅助对仗复查 | 根 LICENSE 为 MIT；模型及训练语料另查 | 查阅。机器断句可能改动诗词句读或版本 |
| [THUCC](https://github.com/THUNLP-MT/THUCC) | 古汉语处理；可对照多版本规范化、标注 | README 研究用途免费，商业许可须洽谈 | 查阅。研究对照 |
| [PKG-Bert](https://github.com/liyuqing1/PKG-Bert) · [论文](https://aclanthology.org/2022.findings-emnlp.171/) | 古诗多模态知识图谱，文本与视觉表征，适合意象链和图文跨模态探索 | 未确认代码、图像和权重许可 | 查阅。现阶段只作为研究线索 |
| [Yi 等，EMNLP 2026](https://aclanthology.org/2026.emnlp-main.1534/) | Honglou-Poem 场景与人物设定 → 创作；Poetry-Tree 通过系统性降质检验评审排序；Poet-4B 用 GRPO 与 Spearman 排序训练 | 已核 ACL 论文记录与 DOI 10.18653/2026.emnlp-main.1534。数据和权重再分发条款未确认 | 查阅。复用评审思路，采用有情境题目和单项损伤样例，诗学排序保留人工说明 |

格律引擎的实际输入来自许可明确、可离线重放的字表。本期实现以「句位搜寻 → 全篇验谱 → 人工辨字和审读」串起来，语义相似度、主题标签和自动评分保留可替换入口。原典和所用版本有冲突时，先把语料的出处链查清，再看押韵是否需另选标准。
