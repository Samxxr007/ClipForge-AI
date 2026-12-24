"""Optional local text-only editorial assistant; facts come from operator notes."""
import json
import urllib.request

def draft(notes, category, model="llama3.2"):
    if not isinstance(notes,str) or len(notes.strip())<100 or len(notes)>10000:
        raise ValueError("Provide 100–10,000 characters of verified editorial notes")
    payload={"model":model,"stream":False,"format":"json","messages":[{"role":"system","content":"Create original editorial commentary, not a summary or transcript. Use only the provided facts. Do not invent quotes, facts, claims or endorsements. Return JSON with title (under 90 characters) and commentary (35–65 words)."},{"role":"user","content":json.dumps({"category":category,"verified_notes":notes})}]}
    req=urllib.request.Request("http://127.0.0.1:11434/api/chat",data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=90) as r:
        result=json.loads(json.load(r)["message"]["content"])
    if not isinstance(result.get("title"),str) or not isinstance(result.get("commentary"),str):
        raise ValueError("Local model returned invalid draft")
    return result
