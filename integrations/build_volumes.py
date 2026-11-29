"""Build Notion source units from pinned selected-edition JSON. Output is UTF-8."""
import argparse
import hashlib
import json
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOKS = {
    "tang": ("唐诗三百首", "4252910a146c816da830f53de372dfb2", "c9522d59b11bf3cd600fffba694fd3d3b4714982"),
    "song": ("宋词三百首", "4252910a146c817b8261f93705f22e03", "7f5bfd0efbb601655b3475468c01ebe91d45c344"),
}

def digest(text):
    return hashlib.sha256("".join(c for c in text if unicodedata.category(c).startswith("L")).encode()).hexdigest()

def build():
    index = json.loads((ROOT/"inheritance/verse-fingerprints.json").read_text(encoding="utf8"))
    known = {item["digest"]: item["source"] for item in index}
    units = []
    for key, (name, parent, blob) in BOOKS.items():
        raw = (ROOT/f"research/{key}_sample.json").read_bytes()
        if hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest() != blob:
            raise ValueError(f"Unexpected version of {name}")
        items = json.loads(raw)
        for offset in range(0,len(items),12):
            body = []
            for pos,p in enumerate(items[offset:offset+12],offset+1):
                sid = f"WX-{key}-{pos:03}"
                title = p.get("title") or p.get("rhythmic") or "佚题"
                lines = p["paragraphs"]
                signature = digest("".join(lines))
                body.append(f"### {sid}　{p['author']}《{title}》")
                prior = known.get(signature)
                if prior:
                    body.append(f"同录正文见 {prior}。起句：{lines[0]}（本卷保留选本记录号。）")
                else:
                    body.extend("> "+line for line in lines)
                    known[signature] = sid
                body.append("")
            end=min(offset+12,len(items))
            text="\n".join(body).strip()
            units.append({"id":f"WX-{key}-v{offset//12+1:02}", "book":key,"source":parent,"start":offset+1,"end":end,
                          "title":f"{name}｜{offset+1:03}—{end:03}","hash":hashlib.sha256(text.encode()).hexdigest(),"content":text})
    return units

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args=parser.parse_args()
    data=build()
    args.output.write_text(json.dumps(data,ensure_ascii=False),encoding="utf8")
    print(len(data),"units")

