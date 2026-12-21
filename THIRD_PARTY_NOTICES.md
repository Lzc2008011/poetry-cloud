# Third-Party Notices

This repository includes or references the following third-party datasets, code, and scholarly sources. Their respective licenses and attribution terms apply.

## 1. chinese-poetry

- **Source**: https://github.com/chinese-poetry/chinese-poetry
- **Pinned commit**: `b8594f81a89752241442f2ce267d6f66f96704ee`
- **License**: MIT License
- **Usage**: Source corpus shards referenced by `corpus/` and `yuanqu/` (Tang poetry, Song poetry, Song ci, and Yuan qu). The full SQLite databases (`corpus/wenxin.sqlite3` and `concordance/concordance.sqlite3`) are excluded from Git and can be rebuilt locally via `corpus/corpus.py`.

## 2. chinese_word_rhyme

- **License**: MIT License (full text preserved in `form/UPSTREAM-MIT.txt`)
- **Copyright**: Copyright (c) 2023 Charles 闵
- **Usage**: Rhyme and tone lookup tables under `form/rhyme.tsv`.

## 3. Ci Tune Patterns (词谱来源)

- **Sources**: Recorded per-tune in `form/patterns.json` (`source` and `notes` fields), citing:
  - Sou-Yun (搜韵) Imperial Ci Tune Registry (`sou-yun.cn`)
  - Long Yusheng (龙榆生), *Tang Song Ci Gelv* (`唐宋词格律`)
- **Note for public release**: `form/longyusheng-source.xml` is an unreferenced raw XML file in this repository. Verify redistribution permissions or remove the raw XML before switching this repository to public; the derived schema lives in `form/patterns.json`.
