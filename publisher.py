"""Real platform adapters. Never retry an ambiguous publication automatically."""
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

SCOPES=["https://www.googleapis.com/auth/youtube.upload"]
ROOT=Path(__file__).resolve().parent
TOKEN=ROOT/"state"/"youtube-token.json"

def youtube_auth():
    from google_auth_oauthlib.flow import InstalledAppFlow
    TOKEN.parent.mkdir(exist_ok=True)
    flow=InstalledAppFlow.from_client_secrets_file(str(ROOT/"client_secrets.json"),SCOPES)
    creds=flow.run_local_server(port=0,access_type="offline",prompt="consent")
    TOKEN.write_text(creds.to_json(),encoding="utf-8")
    try: TOKEN.chmod(0o600)
    except OSError: pass

def youtube(path,title,description,config):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    if not TOKEN.exists(): raise RuntimeError("YouTube not connected; run python publisher.py auth-youtube")
    creds=Credentials.from_authorized_user_file(str(TOKEN),SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN.write_text(creds.to_json(),encoding="utf-8")
    if not creds.valid: raise RuntimeError("YouTube authorization expired")
    api=build("youtube","v3",credentials=creds,cache_discovery=False)
    status={"privacyStatus":config.get("youtube_privacy","private"),"selfDeclaredMadeForKids":bool(config.get("made_for_kids",False))}
    request=api.videos().insert(part="snippet,status",body={"snippet":{"title":title[:100],"description":description[:5000],"categoryId":"27"},"status":status},media_body=MediaFileUpload(str(path),chunksize=8*1024*1024,resumable=True))
    result=None
    while result is None: _,result=request.next_chunk(num_retries=2)
    return result["id"]

def instagram(path,title,description,config):
    import requests
    token=os.environ.get("INSTAGRAM_ACCESS_TOKEN")
    account=str(config.get("instagram_user_id",""))
    version=str(config.get("instagram_graph_version","v26.0"))
    if not token or not account.isdigit() or not re.fullmatch(r"v\d+\.\d+",version): raise RuntimeError("Instagram authorization/configuration missing")
    base=f"https://graph.facebook.com/{version}"
    session=requests.Session(); session.headers["Authorization"]="Bearer "+token
    def request(method,url,**kwargs):
        response=session.request(method,url,timeout=120,**kwargs)
        if not response.ok: raise RuntimeError(f"Instagram HTTP {response.status_code}")
        data=response.json()
        if "error" in data: raise RuntimeError("Instagram API rejected request")
        return data
    container=request("POST",f"{base}/{account}/media",data={"media_type":"REELS","upload_type":"resumable","caption":(title+"\n"+description)[:2200]})
    uri=container["uri"]; cid=container["id"]
    parsed=urlsplit(uri)
    if parsed.scheme!="https" or parsed.hostname!="rupload.facebook.com" or parsed.username or parsed.password or parsed.port not in (None,443):
        raise RuntimeError("Unexpected Instagram upload host")
    with open(path,"rb") as f:
        upload=request("POST",uri,data=f,headers={"Authorization":"OAuth "+token,"offset":"0","file_size":str(path.stat().st_size),"Content-Type":"application/octet-stream"},allow_redirects=False)
    if upload.get("success") is not True: raise RuntimeError("Instagram upload not confirmed")
    for i in range(5):
        state=request("GET",f"{base}/{cid}",params={"fields":"status_code"}).get("status_code")
        if state=="FINISHED": break
        if state in ("ERROR","EXPIRED"): raise RuntimeError("Instagram processing "+state)
        time.sleep(60)
    else: raise RuntimeError("Instagram processing timeout")
    return request("POST",f"{base}/{account}/media_publish",data={"creation_id":cid})["id"]

if __name__=="__main__":
    import sys
    if sys.argv[1:]==["auth-youtube"]: youtube_auth()
    else: print("Usage: python publisher.py auth-youtube")
