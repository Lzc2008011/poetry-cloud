"""Pack verified public-corpus sources into independent, bounded ZIP archives."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import zlib

from corpus import COMMIT, HERE, TYPES, manifest, verified

LICENSE_SHA = "cd6a57cd38bd26ccde0a6708b43ffe1935fff03d"
LICENSE_SIZE = 1076
MAX_SIZE = 45 * 1024 * 1024
# Leave space for ZIP framing, license, instructions and per-archive index.
PAYLOAD_LIMIT = MAX_SIZE - 512 * 1024
LEVEL = 6
NAMES = {("唐", "诗"): "tang-shi", ("宋", "诗"): "song-shi", ("宋", "词"): "song-ci"}


def name_for(path):
    return path.rsplit("/", 1)[-1]


def locate(row, folders):
    _, path, sha, size, *_ = row
    errors = []
    for folder in folders:
        candidate = folder / name_for(path)
        if not candidate.is_file():
            continue
        try:
            return candidate, verified(candidate.read_bytes(), sha, size), None
        except (OSError, ValueError) as error:
            errors.append(str(error))
    return None, None, " | ".join(errors) or "no local copy"


def add(archive, path, data):
    entry = ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
    entry.external_attr = 0o100644 << 16
    archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=LEVEL)


def as_json(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def instructions(name, entries, missing_count):
    counts = f"本卷收录该分组的 {len(entries)} 个已校验分片。"
    if missing_count:
        counts += f"本次导出共缺 {missing_count} 个计划分片。"
    return f"""# 文心公开语料源分片 {name}

{counts}
上游为 chinese-poetry/chinese-poetry，固定提交 {COMMIT}。
各分片的上游路径、记录位置基准、Git blob SHA 和字节数见同目录的 sources.json。
随附的 LICENSE 是该提交的 MIT 许可证，Git blob SHA 为 {LICENSE_SHA}。

每个 ZIP 可单独解压。在已有文心项目根目录中解压所需各卷，分片会写入 corpus/cache/。
以下命令从项目根目录运行。

```powershell
python corpus/corpus.py build --report corpus/coverage.json
python corpus/corpus.py status --require-complete
python corpus/corpus.py query --author "李白" --limit 3
```

没有项目脚本时，请同时取得文心项目包里的 corpus/corpus.py 和 corpus/public-shards.json。
build 会逐项校验固定提交对应的 Git blob SHA，并从现有 SQLite 继续导入。
本卷直接保存经过校验的源字节，无需额外清洗换行。
""".encode("utf-8")


def pack(args):
    folders = [args.cache, *args.input]
    rows = list(manifest(args.manifest))
    groups = defaultdict(list)
    missing = []
    license_data = verified(args.license.read_bytes(), LICENSE_SHA, LICENSE_SIZE)
    for row in rows:
        _, path, sha, _, _, dynasty, genre = row
        candidate, data, error = locate(row, folders)
        if error:
            missing.append({"path": path, "git_blob_sha": sha, "detail": error})
            continue
        estimated = len(zlib.compress(data, level=LEVEL)) + 512
        groups[(dynasty, genre)].append((row, candidate, estimated))
    if missing and not args.allow_partial:
        print(as_json({"expected": len(rows), "missing_or_invalid": missing}).decode(), end="")
        return 1
    if len(missing) == len(rows):
        print("No verified files to pack.", file=sys.stderr)
        return 1

    bundles = []
    for group, entries in sorted(groups.items(), key=lambda entry: NAMES[entry[0]]):
        # Keep consecutive offset ranges in the same archive when possible.
        entries.sort(key=lambda entry: int(name_for(entry[0][1]).split(".")[-2]))
        part = []
        used = 0
        for entry in entries:
            estimated = entry[2]
            if estimated > PAYLOAD_LIMIT:
                raise ValueError(f"single source is too large: {entry[0][1]}")
            if part and used + estimated >= PAYLOAD_LIMIT:
                bundles.append((group, part))
                part, used = [], 0
            part.append(entry)
            used += estimated
        if part:
            bundles.append((group, part))

    args.output.mkdir(parents=True, exist_ok=True)
    index = {"upstream_commit": COMMIT, "maximum_bytes_exclusive": MAX_SIZE,
             "expected": len(rows), "packed": len(rows) - len(missing),
             "missing_or_invalid": missing, "archives": []}
    with TemporaryDirectory(prefix=".wenxin-source-packs-", dir=args.output) as temporary:
        scratch = Path(temporary)
        part_numbers = defaultdict(int)
        for group, entries in bundles:
            part_numbers[group] += 1
            label = f"{NAMES[group]}-{part_numbers[group]:02}"
            stem = f"wenxin-sources-{COMMIT[:8]}-{label}"
            destination = scratch / (stem + ".zip")
            package_dir = f"corpus/source-packs/{stem}"
            sources = []
            with ZipFile(destination, "w", allowZip64=False) as archive:
                for row, candidate, _ in entries:
                    _, path, sha, size, url, *_ = row
                    data = verified(candidate.read_bytes(), sha, size)
                    local = f"corpus/cache/{name_for(path)}"
                    add(archive, local, data)
                    sources.append({"upstream_path": path, "upstream_url": url, "local_file": local,
                                    "git_blob_sha": sha, "bytes": size,
                                    "sha256": hashlib.sha256(data).hexdigest()})
                add(archive, f"{package_dir}/README.md", instructions(label, entries, len(missing)))
                add(archive, f"{package_dir}/LICENSE", license_data)
                add(archive, f"{package_dir}/sources.json", as_json(sources))

            filesize = destination.stat().st_size
            if filesize >= MAX_SIZE:
                raise ValueError(f"archive is {filesize} bytes, over the limit: {destination.name}")
            with ZipFile(destination) as archive:
                corrupt = archive.testzip()
                if corrupt:
                    raise ValueError(f"corrupt ZIP entry: {corrupt}")
            index["archives"].append({"file": destination.name, "group": list(group),
                                      "shards": len(sources), "first": sources[0]["upstream_path"],
                                      "last": sources[-1]["upstream_path"], "bytes": filesize,
                                      "sha256": hashlib.file_digest(destination.open("rb"), "sha256").hexdigest()})
        index_file = scratch / "wenxin-source-packs-index.json"
        index_file.write_bytes(as_json(index))
        artifacts = [scratch / item["file"] for item in index["archives"]] + [index_file]
        for artifact in artifacts:
            previous = args.output / artifact.name
            if previous.exists() and previous.read_bytes() != artifact.read_bytes():
                raise ValueError(f"output already holds a different file: {previous}")
        for artifact in artifacts:
            artifact.replace(args.output / artifact.name)
    print(as_json(index).decode(), end="")
    return 0


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=HERE / "public-shards.json")
    parser.add_argument("--cache", type=Path, default=HERE / "cache")
    parser.add_argument("--input", type=Path, action="append", default=[])
    parser.add_argument("--license", type=Path, default=HERE / "LICENSE.chinese-poetry")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-partial", action="store_true")
    return pack(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
