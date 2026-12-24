"""Prepare a folder of manifests from a verified rights and editorial catalog.

Catalog format: list of objects like source.example.json. Optionally supply
editorial_notes instead of commentary to draft text with local Ollama.
"""
import argparse
import json
from pathlib import Path
import engine
import drafts

def main():
    p=argparse.ArgumentParser()
    p.add_argument("catalog",type=Path)
    p.add_argument("--inbox",type=Path,default=Path(__file__).resolve().parent/"inbox")
    p.add_argument("--model",default="llama3.2")
    a=p.parse_args()
    a.inbox.mkdir(parents=True,exist_ok=True)
    rows=json.loads(a.catalog.read_text(encoding="utf-8"))
    if not isinstance(rows,list): raise ValueError("Catalog must be a list")
    errors=0
    for i,m in enumerate(rows,1):
        try:
            m=dict(m)
            if not m.get("commentary"):
                m.update(drafts.draft(m.get("editorial_notes"),m.get("category"),a.model))
                m["auto_approve"]=False
                m["editorial_preapproved"]=False
            engine.validate(m)
            name=m.get("file","")
            if Path(name).name!=name or not (a.inbox/name).is_file(): raise ValueError("Source must exist in inbox")
            key=engine.hashlib.sha256(json.dumps(m,sort_keys=True).encode()).hexdigest()[:20]
            path=a.inbox/f"batch-{key}.json"
            if not path.exists():
                tmp=path.with_suffix(".tmp"); tmp.write_text(json.dumps(m,indent=2),encoding="utf-8"); tmp.replace(path)
            print(f"Prepared {path.name}")
        except Exception as e:
            errors+=1; print(f"Item {i}: {e}")
    if errors: raise SystemExit(1)

if __name__=="__main__": main()
