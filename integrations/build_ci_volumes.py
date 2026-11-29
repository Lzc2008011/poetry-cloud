"""Build deterministic Notion pages for the seven-author source corpus."""

import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

from build_volumes import digest

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "b8594f81a89752241442f2ce267d6f66f96704ee"
AUTHOR_KEYS = {
    "晏几道": "yanjidao",
    "苏轼": "sushi",
    "秦观": "qinguan",
    "周邦彦": "zhoubangyan",
    "李清照": "liqingzhao",
    "辛弃疾": "xinqiji",
    "姜夔": "jiangkui",
}
SKL30 = "https://app.notion.com/p/4232910a146c81b088d8e55ded4511ca"
VOLUME_SIZE = 28


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8-sig"))


def selected_texts():
    volumes = {row["id"]: row for row in load("manifests/notion-receipts.json")["units"]}
    selected = {}
    for i, work in enumerate(load("research/song_sample.json"), 1):
        unit = volumes[f"WX-song-v{(i - 1) // 12 + 1:02}"]
        selected.setdefault(digest("".join(work["paragraphs"])), {
            "id": f"WX-song-{i:03}",
            "url": unit["url"].split("?")[0],
            "name": unit["title"],
        })
    for row in load("inheritance/verse-fingerprints.json"):
        reference = row["source"]
        url, _, locator = reference.partition(" #")
        if url.startswith("https://"):
            selected.setdefault(row["digest"], {"id": "#" + locator, "url": url, "name": "既有摘录"})
    return selected


def build_work(work, duplicate):
    key, paragraphs = work["id"], work["paragraphs"]
    title = f"### {key}｜{work['rhythmic']}·{work['incipit']}"
    source = work["source"]
    evidence = f"[{source['path']} №{source['index']}]({source['url']})"
    body = []
    if work.get("prologue"):
        body.append("小序｜" + work["prologue"])
    if work.get("tags"):
        body.append("原数据标签｜" + "、".join(work["tags"]))
    if duplicate:
        body.append(f'正文见 <mention url="{duplicate["url"]}">{duplicate["name"]}</mention> {duplicate["id"]}。')
    else:
        body.append("> " + "<br />".join(paragraphs))
    return "\n\n".join([title, evidence, *body])


def build():
    by_author = defaultdict(list)
    for line in (ROOT / "ci-studies/records.jsonl").read_text(encoding="utf-8-sig").splitlines():
        record = json.loads(line)
        by_author[record["author"]].append(record)

    selected = selected_texts()
    sources, units = [], []
    for author, key in AUTHOR_KEYS.items():
        records = by_author[author]
        provenance = {w["source"]["path"]: w["source"] for w in records}
        stable_id = f"WX-ci-{key}"
        title = f"{author}词｜chinese-poetry 固定文本"
        sources.append({
            "id": stable_id,
            "properties": {
                "名称": title, "作者 / 机构": author, "版本": COMMIT,
                "备注": stable_id, "状态": "已核验", "来源类型": "数据集",
                "领域": '["诗歌","创作"]', "主空间": "写作与创作",
                "原始链接": f"https://github.com/chinese-poetry/chinese-poetry/tree/{COMMIT}",
                "许可信息": "chinese-poetry 仓库 MIT。古典词正文。保留数据版本与原行位置。",
                "关联技能": [SKL30],
            },
            "content": "\n\n".join([
                f"固定数据版本 {COMMIT}。该作者共 {len(records)} 条，从下列数据文件依原次序提取。保留数据异文、短残篇和原标点。",
                "定位中的 № 表示源 JSON 数组自 0 起算的下标。正文字符相同（忽略标点与空白）时引用既有选本卷或摘录，小序仍单独保留。",
                *[f"- [{path}]({s['url']}) · blob `{s['blob']}`" for path, s in provenance.items()],
            ]),
        })
        for offset in range(0, len(records), VOLUME_SIZE):
            batch = records[offset:offset + VOLUME_SIZE]
            seq = offset // VOLUME_SIZE + 1
            volume_id = f"{stable_id}-v{seq:02}"
            matches = {w["id"]: selected.get(digest("".join(w["paragraphs"]))) for w in batch}
            matches = {k: v for k, v in matches.items() if v}
            content = "\n\n".join([
                f"{volume_id}｜{author}词。作者序 {offset + 1}–{offset + len(batch)}，共 {len(batch)} 条。",
                *[build_work(w, matches.get(w["id"])) for w in batch],
            ])
            units.append({
                "id": volume_id,
                "source_id": stable_id,
                "record_ids": [w["id"] for w in batch],
                "linked_duplicates": matches,
                "properties": {
                    "名称": f"{author}词｜{offset + 1:03}—{offset + len(batch):03}",
                    "定位信息": volume_id,
                    "内容哈希": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                    "单元类型": "Chapter",
                    "提取状态": "Reviewed",
                    "顺序": seq,
                    "摘要": f"{len(batch)} 条，{len(matches)} 条正文引用既有文本。",
                },
                "content": content,
            })
    return {"commit": COMMIT, "sources": sources, "units": units}


if __name__ == "__main__":
    data = build()
    if sys.argv[1:] == ["index"]:
        for unit in data["units"]:
            unit.pop("content")
    elif len(sys.argv) == 3:
        start, end = map(int, sys.argv[1:])
        data = data["units"][start:end]
    print(json.dumps(data, ensure_ascii=False))
