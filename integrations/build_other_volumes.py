"""Build Notion source and volume pages for the other-periods corpus."""

import hashlib
import json

from build_ci_volumes import COMMIT, ROOT, SKL30, VOLUME_SIZE, selected_texts
from build_volumes import digest


SOURCES = {
    "shijing": ("诗经", "先秦"),
    "chuci": ("楚辞", "先秦至汉"),
    "huajianji": ("花间集", "五代"),
    "nantang": ("南唐二主词", "五代"),
    "nalan": ("纳兰性德词", "清"),
}


def render_work(record, duplicate):
    source = record["source"]
    title = "｜".join(dict.fromkeys(v for v in (record["rhythmic"], record["title"]) if v))
    context = " · ".join(dict.fromkeys(
        v for v in (record["author"], record["chapter"], record["section"]) if v
    ))
    locator = f"[{source['path']} №{source['record_index']}]({source['url']})"
    if duplicate:
        body = f'正文见 <mention url="{duplicate["url"]}">{duplicate["name"]}</mention> {duplicate["id"]}。'
    else:
        body = "\n".join(f"> {paragraph}" for paragraph in record["paragraphs"])
    return "\n\n".join(filter(None, (f"### {record['record_id']}｜{title}", context, locator, body)))


def build():
    records_path = ROOT / "other-periods/records.jsonl"
    grouped = {source: [] for source in SOURCES}
    for line in records_path.read_text(encoding="utf-8-sig").splitlines():
        record = json.loads(line)
        key = record["record_id"].split(":")[1]
        if key.startswith("huajianji-"):
            key = "huajianji"
        grouped[key].append(record)

    selected = selected_texts()
    sources, units = [], []
    for key, (label, period) in SOURCES.items():
        records = grouped[key]
        provenance = {r["source"]["path"]: r["source"] for r in records}
        stable_id = f"WX-other-{key}"
        first_source = next(iter(provenance.values()))
        source_url = first_source["url"]
        if len(provenance) > 1:
            source_url = source_url.rsplit("/", 1)[0].replace("/blob/", "/tree/", 1)
        sources.append({
            "id": stable_id,
            "records": len(records),
            "properties": {
                "名称": f"{label}｜chinese-poetry 固定文本",
                "作者 / 机构": "chinese-poetry 数据集",
                "版本": COMMIT,
                "备注": stable_id,
                "状态": "已核验",
                "来源类型": "数据集",
                "领域": '["诗歌","创作"]',
                "主空间": "写作与创作",
                "原始链接": source_url,
                "许可信息": "chinese-poetry 仓库 MIT。古典文本。保留数据版本与原行位置。",
                "关联技能": [SKL30],
            },
            "content": "\n\n".join([
                f"{label}（{period}）共 {len(records)} 条。固定数据版本 {COMMIT}。",
                "定位中的 № 表示源 JSON 数组自 0 起算的下标。保留数据原文、分段、标点和篇章。版本未逐条校勘。正文忽略标点与空白后与已有摘录一致时，引用既有摘录。",
                *[f"- [{path}]({s['url']}) · blob `{s['blob_sha']}`" for path, s in provenance.items()],
            ]),
        })
        for offset in range(0, len(records), VOLUME_SIZE):
            batch = records[offset:offset + VOLUME_SIZE]
            seq = offset // VOLUME_SIZE + 1
            volume_id = f"{stable_id}-v{seq:02}"
            duplicates = {
                r["record_id"]: selected[digest("".join(r["paragraphs"]))]
                for r in batch if digest("".join(r["paragraphs"])) in selected
            }
            content = "\n\n".join([
                f"{volume_id}｜{label}（{period}）。选源序 {offset + 1}–{offset + len(batch)}，共 {len(batch)} 条。",
                *[render_work(r, duplicates.get(r["record_id"])) for r in batch],
            ])
            units.append({
                "id": volume_id,
                "source_id": stable_id,
                "record_ids": [r["record_id"] for r in batch],
                "linked_duplicates": duplicates,
                "properties": {
                    "名称": f"{label}｜{offset + 1:03}—{offset + len(batch):03}",
                    "定位信息": volume_id,
                    "内容哈希": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                    "单元类型": "Chapter",
                    "提取状态": "Reviewed",
                    "顺序": seq,
                    "摘要": f"{len(batch)} 条，{len(duplicates)} 条正文引用既有文本。",
                },
                "content": content,
            })
    return {"commit": COMMIT, "sources": sources, "units": units}


if __name__ == "__main__":
    import sys

    data = build()
    if sys.argv[1:] == ["sources"]:
        data = data["sources"]
    elif sys.argv[1:] == ["index"]:
        for unit in data["units"]:
            unit.pop("content")
        data = data["units"]
    elif len(sys.argv) == 3:
        start, end = map(int, sys.argv[1:])
        data = data["units"][start:end]
    print(json.dumps(data, ensure_ascii=False))
