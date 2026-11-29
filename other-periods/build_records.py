import hashlib
import json
from pathlib import Path
from urllib.parse import quote


ROOT = Path(__file__).resolve().parent
REPOSITORY = 'chinese-poetry/chinese-poetry'
COMMIT = 'b8594f81a89752241442f2ce267d6f66f96704ee'


def git_blob_sha(data):
    return hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()


def build_records():
    manifest = json.loads((ROOT / 'sources.json').read_text(encoding='utf-8'))
    records = []
    for source in manifest['sources']:
        data = (ROOT / 'raw' / source['local_file']).read_bytes()
        if git_blob_sha(data) != source['blob_sha']:
            raise ValueError(f'Git blob mismatch for {source["path"]}')
        if not source.get('text_field'):
            continue
        entries = json.loads(data)
        if len(entries) != source['records']:
            raise ValueError(f'Record count mismatch for {source["path"]}')
        url = f'https://github.com/{REPOSITORY}/blob/{COMMIT}/{quote(source["path"])}'
        for index, entry in enumerate(entries):
            paragraphs = entry[source['text_field']]
            if not isinstance(paragraphs, list) or any(not isinstance(p, str) for p in paragraphs):
                raise ValueError(f'Expected paragraphs at {source["path"]}#{index}')
            records.append({
                'record_id': f'other-periods:{Path(source["local_file"]).stem}:{index + 1}',
                'collection': source['collection'],
                'period': source['period'],
                'title': entry.get('title'),
                'author': entry.get('author'),
                'rhythmic': entry.get('rhythmic'),
                'chapter': entry.get('chapter'),
                'section': entry.get('section'),
                'paragraphs': paragraphs,
                'raw_text': '\n'.join(paragraphs),
                'source': {
                    'repository': REPOSITORY, 'commit': COMMIT, 'path': source['path'],
                    'blob_sha': source['blob_sha'], 'record_index': index, 'url': url,
                },
                'variant_status': 'not_collated',
            })
    output = ROOT / 'records.jsonl'
    output.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in records),
                      encoding='utf-8', newline='\n')
    print(f'{len(records)} records')


if __name__ == '__main__':
    build_records()
