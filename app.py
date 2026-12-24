"""Single-process local studio. Run with one worker on 127.0.0.1."""
import datetime as dt
import json
import os
import secrets
import shutil
import sqlite3
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from zoneinfo import ZoneInfo
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
import engine
import publisher
import discovery
import originals

ROOT=Path(__file__).resolve().parent
STATE=Path(os.getenv("CLIPFORGE_STATE",str(ROOT/"state"))).resolve()
INBOX=Path(os.getenv("CLIPFORGE_INBOX",str(ROOT/"inbox"))).resolve()
OUT=STATE/"renders"
for p in (STATE,INBOX,OUT): p.mkdir(parents=True,exist_ok=True)
CONFIG=ROOT/"config.json"
DEFAULT={"enabled":False,"auto_publish":False,"auto_approve":False,"daily_target":2,"timezone":"Asia/Kolkata","publish_times":["12:00","19:00"],"platforms":[],"transcribe":True,"youtube_privacy":"private","auto_discovery":False,"auto_discovery_approve":False,"gemini_model":"gemini-3.5-flash-lite"}
KEY=secrets.token_urlsafe(32)
STOP=threading.Event()
WAKE=threading.Event()
LOCK=threading.Lock()
HASH_CACHE={}

@contextmanager
def db():
    c=sqlite3.connect(STATE/"studio.db",timeout=30)
    c.row_factory=sqlite3.Row
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback(); raise
    finally: c.close()

def init():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, source TEXT NOT NULL, source_hash TEXT NOT NULL, meta TEXT NOT NULL, category TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL, rendered TEXT, quality TEXT, approved INTEGER DEFAULT 0, scheduled TEXT, error TEXT);
        CREATE TABLE IF NOT EXISTS receipts(job_id INTEGER NOT NULL, platform TEXT NOT NULL, status TEXT NOT NULL, remote_id TEXT, error TEXT, PRIMARY KEY(job_id,platform));
        CREATE TABLE IF NOT EXISTS issues(path TEXT PRIMARY KEY, message TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS discovery_runs(day TEXT PRIMARY KEY, attempts INTEGER NOT NULL DEFAULT 0, next_attempt TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS discovered_assets(asset_id TEXT PRIMARY KEY, source_url TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL);
        """)
        c.execute("UPDATE jobs SET status='queued', error='Interrupted render; will restart' WHERE status='rendering'")
        c.execute("UPDATE receipts SET status='uncertain', error='Interrupted publication; verify platform before retrying' WHERE status='publishing'")
        c.execute("UPDATE jobs SET status='attention',error='Interrupted publication; verify remote platform' WHERE status='publishing'")

def config():
    result=DEFAULT.copy()
    if CONFIG.exists(): result.update(json.loads(CONFIG.read_text(encoding="utf-8")))
    if type(result["daily_target"])!=int or not 1<=result["daily_target"]<=2: raise ValueError("daily_target must be 1 or 2")
    if not isinstance(result["platforms"],list) or any(p not in ("youtube","instagram") for p in result["platforms"]) or len(set(result["platforms"]))!=len(result["platforms"]): raise ValueError("Invalid platforms")
    ZoneInfo(result["timezone"])
    if len(result["publish_times"])!=2: raise ValueError("Exactly two publish times required")
    for v in result["publish_times"]: dt.datetime.strptime(v,"%H:%M")
    return result

def now(): return dt.datetime.now(dt.timezone.utc)
def stamp(): return now().isoformat()
def localnow(cfg): return now().astimezone(ZoneInfo(cfg["timezone"]))
def schedule(cfg):
    local=localnow(cfg)
    with db() as c:
        used={r[0] for r in c.execute("SELECT scheduled FROM jobs WHERE scheduled IS NOT NULL AND status NOT IN ('rejected','failed')")}
    for day in range(365):
        for t in sorted(cfg["publish_times"][:cfg["daily_target"]]):
            h,m=map(int,t.split(":"))
            slot=(local+dt.timedelta(days=day)).replace(hour=h,minute=m,second=0,microsecond=0)
            utc=slot.astimezone(dt.timezone.utc).isoformat()
            if slot>local and utc not in used: return utc
    raise RuntimeError("Schedule full")

def update(id,**values):
    allowed={"status","rendered","quality","approved","scheduled","error"}
    if not set(values)<=allowed: raise ValueError("Unexpected fields")
    with db() as c: c.execute("UPDATE jobs SET "+",".join(k+"=?" for k in values)+" WHERE id=?",(*values.values(),id))

def discover():
    manifests=list(INBOX.glob("*.json"))
    with db() as c:
        for manifest in manifests:
            try:
                if manifest.is_symlink(): raise ValueError("Manifest symlink not permitted")
                meta,source=engine.read_source(manifest,INBOX)
                stat=source.stat()
                signature=(stat.st_size,stat.st_mtime_ns)
                cached=HASH_CACHE.get(str(source))
                file_hash=cached[1] if cached and cached[0]==signature else engine.digest(source)
                HASH_CACHE[str(source)]=(signature,file_hash)
                # Same video and clip range cannot be imported twice with altered titles.
                key=engine.hashlib.sha256((file_hash+":"+str(float(meta.get("start") or 0))+":"+str(float(meta.get("duration") or 45))).encode()).hexdigest()
                c.execute("INSERT OR IGNORE INTO jobs(fingerprint,source,source_hash,meta,category,title,status,created) VALUES(?,?,?,?,?,?,'queued',?)",(key,str(source),file_hash,json.dumps(meta),meta["category"],meta["title"],stamp()))
                c.execute("DELETE FROM issues WHERE path=?",(manifest.name,))
            except Exception as e:
                c.execute("INSERT INTO issues VALUES(?,?) ON CONFLICT(path) DO UPDATE SET message=excluded.message",(manifest.name,str(e)[:500]))
        for r in c.execute("SELECT path FROM issues").fetchall():
            if not r[0].startswith("[") and r[0] not in {p.name for p in manifests}: c.execute("DELETE FROM issues WHERE path=?",(r[0],))

def produce(cfg):
    day=localnow(cfg).replace(hour=0,minute=0,second=0,microsecond=0).astimezone(dt.timezone.utc).isoformat()
    with db() as c:
        count=c.execute("SELECT count(*) FROM jobs WHERE rendered>=?",(day,)).fetchone()[0]
        row=c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
    if count>=cfg["daily_target"] or not row: return False
    id=row["id"]; update(id,status="rendering",error=None)
    try:
        meta=engine.validate(json.loads(row["meta"]))
        source=Path(row["source"]).resolve()
        if source.parent!=INBOX.resolve() or engine.digest(source)!=row["source_hash"]: raise ValueError("Source changed after rights registration")
        quality=engine.render(source,meta,OUT/f"{id}.mp4",cfg["transcribe"])
        auto=(cfg["auto_approve"] is True and meta.get("auto_approve") is True and meta.get("editorial_preapproved") is True and (not quality["audio"] or quality["captions"]))
        update(id,status="approved" if auto else "review",approved=int(auto),rendered=stamp(),quality=json.dumps(quality),error=None)
    except Exception as e: update(id,status="failed",error=str(e)[:1500])
    return True

def enqueue_approved(cfg):
    if not cfg["auto_publish"] or not cfg["platforms"]: return
    with db() as c: rows=c.execute("SELECT id FROM jobs WHERE status='approved' AND approved=1").fetchall()
    for row in rows: update(row[0],status="scheduled",scheduled=schedule(cfg))

def publish_due(cfg):
    if not cfg["auto_publish"] or not cfg["platforms"]: return
    with db() as c:
        row=c.execute("SELECT * FROM jobs WHERE status='scheduled' AND approved=1 AND scheduled<=? ORDER BY scheduled LIMIT 1",(stamp(),)).fetchone()
    if not row: return
    id=row["id"]; file=OUT/f"{id}.mp4"; meta=json.loads(row["meta"])
    if dt.datetime.fromisoformat(row["scheduled"]).astimezone(ZoneInfo(cfg["timezone"])).date()<localnow(cfg).date():
        update(id,scheduled=schedule(cfg)); return
    try:
        engine.validate(meta)
        if engine.digest(file)!=json.loads(row["quality"])["sha256"]: raise ValueError("Rendered video changed after approval")
        if not cfg.get("platforms"): return
        if "youtube" in cfg["platforms"] and not publisher.TOKEN.exists():
            raise RuntimeError("YouTube authorization missing; connect account before rescheduling")
        if "instagram" in cfg["platforms"] and not (os.environ.get("INSTAGRAM_ACCESS_TOKEN") and cfg.get("instagram_user_id")):
            raise RuntimeError("Instagram authorization missing; connect account before rescheduling")
        with db() as c:
            claimed=c.execute("UPDATE jobs SET status='publishing',error=NULL WHERE id=? AND status='scheduled' AND approved=1",(id,))
            if claimed.rowcount!=1: return
        for platform in cfg["platforms"]:
            with db() as c:
                receipt=c.execute("SELECT * FROM receipts WHERE job_id=? AND platform=?",(id,platform)).fetchone()
                if receipt:
                    if receipt["status"]=="published": continue
                    raise RuntimeError(f"{platform}: previous attempt needs reconciliation")
                c.execute("INSERT INTO receipts(job_id,platform,status) VALUES(?,?,'publishing')",(id,platform))
            try:
                if platform=="youtube":
                    remote=publisher.youtube(file,meta["title"],engine.description(meta),cfg)
                else:
                    remote=publisher.instagram(file,meta["title"],engine.description(meta),cfg)
                with db() as c: c.execute("UPDATE receipts SET status='published',remote_id=? WHERE job_id=? AND platform=?",(str(remote),id,platform))
            except Exception:
                # Do not retry ambiguous remote mutations. No tokens/error bodies stored.
                with db() as c: c.execute("UPDATE receipts SET status='uncertain',error='Verify account and remote publication before reconciling' WHERE job_id=? AND platform=?",(id,platform))
                raise RuntimeError(f"{platform}: publication failed or unconfirmed; verify account and platform")
        update(id,status="published")
    except Exception as e: update(id,status="attention",error=str(e)[:500])

def auto_source(cfg):
    if not cfg.get("auto_discovery"): return
    day=localnow(cfg).date().isoformat()
    daystart=localnow(cfg).replace(hour=0,minute=0,second=0,microsecond=0).astimezone(dt.timezone.utc).isoformat()
    with db() as c:
        pending=c.execute("SELECT count(*) FROM jobs WHERE status IN ('queued','rendering')").fetchone()[0]
        completed=c.execute("SELECT count(*) FROM jobs WHERE rendered>=?",(daystart,)).fetchone()[0]
        if pending+completed>=cfg["daily_target"]: return
        c.execute("INSERT OR IGNORE INTO discovery_runs(day) VALUES(?)",(day,))
        entry=c.execute("SELECT * FROM discovery_runs WHERE day=?",(day,)).fetchone()
        if entry["attempts"]>=4 or entry["next_attempt"]>stamp(): return
        c.execute("UPDATE discovery_runs SET attempts=attempts+1,next_attempt=? WHERE day=?",((now()+dt.timedelta(minutes=20)).isoformat(),day))
        used={r[0] for r in c.execute("SELECT asset_id FROM discovered_assets")}
    try:
        if not os.environ.get("GEMINI_API_KEY"): raise RuntimeError("Gemini API key missing. Set GEMINI_API_KEY and restart.")
        offset=(localnow(cfg).date().toordinal()*2+entry["attempts"])%len(discovery.TOPICS)
        # Rank eligible candidates and try a different asset after editorial rejection.
        # Keep the same three-request budget across both candidates.
        candidates={}
        for i in range(2):
            category,query=discovery.TOPICS[(offset+i)%len(discovery.TOPICS)]
            for page in discovery.commons_search(query):
                item=discovery.candidate(page,category)
                if item and item["id"] not in used:
                    candidates.setdefault(item["id"],item)
        if not candidates:
            if originals.seed(INBOX,1):
                discover()
                with db() as c: c.execute("DELETE FROM issues WHERE path='[discovery]'")
                return
            raise RuntimeError("No new rights-matching media found and original starter library is exhausted; add authorized sources or wait for new discoveries")
        budget=[3]
        rejected=[]
        for chosen in sorted(candidates.values(),key=discovery.source_rank,reverse=True)[:2]:
            if budget[0]<2: break
            with db() as c:
                c.execute("INSERT INTO discovered_assets VALUES(?,?,?,?)",(chosen["id"],chosen["source_url"],"preparing",stamp()))
            try:
                discovery.prepare(chosen,cfg,INBOX,budget)
            except discovery.SourceRejected as e:
                with db() as c: c.execute("UPDATE discovered_assets SET status='failed' WHERE asset_id=?",(chosen["id"],))
                rejected.append(str(e)); continue
            except Exception:
                with db() as c: c.execute("UPDATE discovered_assets SET status='failed' WHERE asset_id=?",(chosen["id"],))
                raise
            with db() as c:
                c.execute("UPDATE discovered_assets SET status='prepared' WHERE asset_id=?",(chosen["id"],))
                c.execute("DELETE FROM issues WHERE path='[discovery]'")
            discover()
            return
        if originals.seed(INBOX,1):
            discover()
            with db() as c: c.execute("DELETE FROM issues WHERE path='[discovery]'")
            return
        raise RuntimeError("Editorial checks rejected candidate(s) and original starter library is exhausted. Next discovery will try new sources. "+"; ".join(rejected))
    except Exception as e:
        with db() as c: c.execute("INSERT OR REPLACE INTO issues VALUES('[discovery]',?)",(str(e)[:500],))

def cycle():
    with LOCK:
        cfg=config()
        discover()
        if not cfg["enabled"]: return
        enqueue_approved(cfg); publish_due(cfg)
        auto_source(cfg)
        for _ in range(cfg["daily_target"]):
            if STOP.is_set() or not config()["enabled"] or not produce(config()): break
        enqueue_approved(config())

def worker():
    while not STOP.is_set():
        try:
            cycle()
            with db() as c: c.execute("DELETE FROM issues WHERE path='[worker]'")
        except Exception as e:
            with db() as c: c.execute("INSERT OR REPLACE INTO issues VALUES('[worker]',?)",(str(e)[:500],))
        WAKE.wait(30); WAKE.clear()

@asynccontextmanager
async def lifespan(app):
    init(); STOP.clear(); t=threading.Thread(target=worker,daemon=True); t.start()
    yield
    STOP.set(); WAKE.set(); t.join(timeout=2)

app=FastAPI(title="ClipForge AI",lifespan=lifespan,docs_url=None,redoc_url=None)
@app.middleware("http")
async def local_only(request:Request,call_next):
    host=request.headers.get("host","").split(":")[0]
    if host not in ("localhost","127.0.0.1","testserver"):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail":"Local access only"},403)
    if request.method not in ("GET","HEAD","OPTIONS") and request.headers.get("x-clipforge-key")!=KEY:
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail":"Invalid session"},403)
    response=await call_next(request)
    response.headers["Cache-Control"]="no-store"
    response.headers["X-Content-Type-Options"]="nosniff"
    return response

@app.get("/")
def index(): return FileResponse(ROOT/"index.html")
@app.get("/api/state")
def state():
    try: cfg=config()
    except Exception as e: cfg=DEFAULT|{"configuration_error":str(e)}
    with db() as c:
        jobs=[dict(r) for r in c.execute("SELECT id,title,category,status,created,rendered,quality,approved,scheduled,error FROM jobs ORDER BY id DESC")]
        receipts=[dict(r) for r in c.execute("SELECT * FROM receipts")]
        issues=[dict(r) for r in c.execute("SELECT * FROM issues")]
        discovered=[dict(r) for r in c.execute("SELECT * FROM discovered_assets ORDER BY created DESC LIMIT 20")]
    return {"key":KEY,"config":{k:cfg[k] for k in DEFAULT if k in cfg},"config_error":cfg.get("configuration_error"),"jobs":jobs,"receipts":receipts,"issues":issues,"discovered":discovered,"checks":{"gemini":bool(os.environ.get("GEMINI_API_KEY")),"ffmpeg":bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),"youtube":publisher.TOKEN.exists(),"instagram":bool(os.environ.get("INSTAGRAM_ACCESS_TOKEN") and cfg.get("instagram_user_id"))},"inbox":str(INBOX)}

@app.get("/api/video/{id}")
def video(id:int):
    file=OUT/f"{id}.mp4"
    if not file.exists(): raise HTTPException(404,"Video not ready")
    return FileResponse(file,media_type="video/mp4")

class Settings(BaseModel):
    enabled:bool
    auto_approve:bool
    auto_publish:bool
    platforms:list[str]
    auto_discovery:bool=False
    auto_discovery_approve:bool=False

@app.post("/api/settings")
def settings(s:Settings):
    if set(s.platforms)-{"youtube","instagram"}: raise HTTPException(400,"Invalid platform")
    cfg=config(); cfg.update(s.model_dump()); tmp=CONFIG.with_suffix(".tmp"); tmp.write_text(json.dumps(cfg,indent=2),encoding="utf-8"); tmp.replace(CONFIG)
    WAKE.set(); return {"ok":True}

@app.post("/api/scan")
def scan(): WAKE.set(); return {"ok":True}

@app.post("/api/jobs/{id}/{action}")
def job_action(id:int,action:str):
    with db() as c: row=c.execute("SELECT * FROM jobs WHERE id=?",(id,)).fetchone()
    if not row: raise HTTPException(404)
    if action=="resume":
        if row["status"]!="attention": raise HTTPException(409,"Job is not waiting for attention")
        with db() as c:
            if c.execute("SELECT 1 FROM receipts WHERE job_id=? AND status!='published'",(id,)).fetchone():
                raise HTTPException(409,"Uncertain platform result: verify remote account before reconciling")
            c.execute("UPDATE jobs SET status='approved',scheduled=NULL,error=NULL WHERE id=? AND status='attention'",(id,))
        WAKE.set(); return {"ok":True}
    transitions={"approve":({"review"},"approved"),"reject":({"review","approved","scheduled"},"rejected"),"retry":({"failed"},"queued"),"unschedule":({"scheduled"},"review")}
    if action not in transitions or row["status"] not in transitions[action][0]: raise HTTPException(409,"Action not valid for current state")
    new=transitions[action][1]
    with db() as c:
        result=c.execute("UPDATE jobs SET status=?,approved=?,scheduled=NULL,error=NULL WHERE id=? AND status=?",(new,int(new=="approved"),id,row["status"]))
        if result.rowcount!=1: raise HTTPException(409,"Job state changed")
    WAKE.set(); return {"ok":True}

if __name__=="__main__":
    import uvicorn
    uvicorn.run(app,host="127.0.0.1",port=8765)
