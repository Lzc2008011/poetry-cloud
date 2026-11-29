"""Package the portable project, excluding regenerable build outputs. Run from any directory."""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def make_package(destination, shard_dirs, source_package=None):
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    included = {}
    staging = destination.with_name(destination.name + ".tmp")
    with zipfile.ZipFile(staging, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=7) as bundle:
        for path in sorted(ROOT.rglob("*")):
            relative = path.relative_to(ROOT)
            if not path.is_file() or path == destination or any(p in {".git", "__pycache__", ".pytest_cache"} for p in relative.parts):
                continue
            if any(part.startswith(".build-") for part in relative.parts):
                continue
            if relative.parts[:2] == ("large-study", "current"):
                continue
            if (relative.parts[0] in {"corpus", "concordance"} and (path.suffix in {".sqlite3", ".sqlite", ".db"} or "cache" in relative.parts)) or path.name.endswith(("-wal", "-journal", "-shm", ".pyc", ".tmp", ".zip")):
                continue
            name = "wenxin/" + relative.as_posix()
            payload = path.read_bytes()
            bundle.writestr(name, payload)
            included[name] = hashlib.sha256(payload).hexdigest()
        archive_name = "wenxin/verified-corpus.tar.xz"
        if source_package:
            with zipfile.ZipFile(source_package) as frozen:
                payload = frozen.read(archive_name)
                hashes = json.loads(frozen.read("wenxin/FILE-SHA256.json"))
                if hashlib.sha256(payload).hexdigest() != hashes[archive_name]:
                    raise ValueError("Source archive checksum mismatch")
            bundle.writestr(archive_name, payload, compress_type=zipfile.ZIP_STORED)
            included[archive_name] = hashes[archive_name]
        elif shard_dirs:
            import io
            import lzma
            import tarfile
            manifest=json.loads((ROOT/"corpus/public-shards.json").read_text(encoding="utf-8-sig"))
            packed=io.BytesIO()
            with lzma.LZMAFile(packed, "w", preset=5) as compressed, tarfile.open(fileobj=compressed, mode="w|") as tar:
                for record in manifest:
                    filename=Path(record["path"]).name
                    source=next((d/filename for d in shard_dirs if (d/filename).is_file()), None)
                    if source is None:
                        raise FileNotFoundError(filename)
                    raw=source.read_bytes()
                    if len(raw)==record["size"]+1 and raw.endswith(b"\n"):
                        raw=raw[:-1]
                    digest=hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()
                    if digest!=record["sha"]:
                        raise ValueError(f"Wrong Git blob: {filename}")
                    info=tarfile.TarInfo("corpus/cache/"+filename)
                    info.size=len(raw)
                    tar.addfile(info,io.BytesIO(raw))
            payload=packed.getvalue()
            bundle.writestr(archive_name,payload,compress_type=zipfile.ZIP_STORED)
            included[archive_name]=hashlib.sha256(payload).hexdigest()
        bundle.writestr("wenxin/FILE-SHA256.json", json.dumps(included, ensure_ascii=False, indent=2))
    with zipfile.ZipFile(staging) as archive:
        assert archive.testzip() is None
        assert all(hashlib.sha256(archive.read(name)).hexdigest() == digest for name,digest in included.items())
        assert "wenxin/.agents/skills/compose-wenxin/SKILL.md" in included
    staging.replace(destination)
    return len(included)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--shards", type=Path, nargs="+", default=[])
    source.add_argument("--source-package", type=Path)
    args=parser.parse_args()
    print(make_package(args.destination, args.shards, args.source_package), "files")

