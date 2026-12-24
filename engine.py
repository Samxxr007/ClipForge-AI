"""Local, rights-first video production. No media scraping or generated music."""
import hashlib
import json
import math
import re
import shutil
import subprocess
import textwrap
from pathlib import Path

CATEGORIES = ["Podcast and interview highlights", "Movie commentary", "AI and technology", "Business documentaries", "Motivational stories", "Comic lore", "Movie podcasts and interviews", "Cinema secrets"]
RIGHTS = {"owned", "licensed", "public_domain", "cc_by", "cc0"}
EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}

def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def run(args, timeout=1800, cwd=None):
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError(result.stderr[-1300:] or "Media command failed")
    return result.stdout

def probe(path):
    return json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], 30))

def validate(m):
    if not isinstance(m, dict):
        raise ValueError("Manifest must be a JSON object")
    if m.get("category") not in CATEGORIES:
        raise ValueError("Choose a supported category")
    for field in ("title", "creator", "rights_evidence", "commentary"):
        if not isinstance(m.get(field), str) or not m[field].strip():
            raise ValueError(f"Missing {field}")
    if m.get("rights") not in RIGHTS or m.get("commercial_edit_distribution") is not True:
        raise ValueError("Commercial editing and distribution permissions required")
    if m.get("rights") == "cc_by" and not m.get("source_url"):
        raise ValueError("CC BY requires attribution source URL")
    if m["rights_evidence"].lower().startswith("replace") or m["commentary"].lower().startswith("replace"):
        raise ValueError("Replace template placeholders with actual evidence and commentary")
    if len(m["commentary"].split()) < 12:
        raise ValueError("Supply at least 12 words of original editorial commentary")
    if m.get("audio_authorized") is not True and m.get("keep_audio") is True:
        raise ValueError("Retaining source audio requires explicit rights")
    if m.get("auto_approve") is True and m.get("editorial_preapproved") is not True:
        raise ValueError("Automatic approval requires a preapproved editorial plan")
    if len(m["title"]) > 100 or len(m["commentary"]) > 1800:
        raise ValueError("Title or commentary too long")
    if m.get("start") is not None and (not isinstance(m["start"], (int,float)) or not math.isfinite(m["start"]) or m["start"] < 0):
        raise ValueError("Invalid clip start")
    if m.get("duration") is not None and (not isinstance(m["duration"], (int,float)) or not 15 <= m["duration"] <= 60):
        raise ValueError("Duration must be 15–60 seconds")
    return m

def read_source(manifest, inbox):
    m = validate(json.loads(manifest.read_text(encoding="utf-8")))
    name = m.get("file", "")
    if not isinstance(name, str) or Path(name).name != name or Path(name).suffix.lower() not in EXTENSIONS:
        raise ValueError("Source must be a local video basename in inbox")
    source = (inbox / name).resolve()
    if source.parent != inbox.resolve() or not source.is_file():
        raise ValueError("Source file missing or outside inbox")
    return m, source

def segments(source, language=None):
    from faster_whisper import WhisperModel
    model = WhisperModel("base", device="cpu", compute_type="int8")
    result, _ = model.transcribe(str(source), language=language, vad_filter=True)
    return [(float(s.start), float(s.end), s.text.strip()) for s in result if s.text.strip()]

def choose_segment(items, length, total):
    # Prefer complete, information-dense utterances over silent segments.
    best = (0.0, -1.0)
    for i, (a,b,t) in enumerate(items):
        if a+length > total: continue
        words = " ".join(x[2] for x in items[i:] if x[1] <= a+length).split()
        score = min(len(words), 115) + 3*sum(w.lower().strip(".,!?") in {"because","how","why","learned","mistake","important","result"} for w in words)
        if score > best[1]: best=(a,score)
    return best[0]

def ass_time(t):
    n = max(0,round(t*100))
    return f"{n//360000}:{n//6000%60:02}:{n//100%60:02}.{n%100:02}"

def safe_ass(t):
    return str(t).replace("\\","／").replace("{","(").replace("}",")").replace("\n"," ").replace("\r"," ")

def lines(t, width):
    return r"\N".join(safe_ass(s) for s in textwrap.wrap(str(t),width=width))

def make_subs(path, meta, clips, start, end):
    head = """[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,Arial,42,&H00FFFFFF,&H000000FF,&H00141414,&H90000000,-1,0,0,0,100,100,0,0,1,3,0,8,55,55,90,1
Style: Caption,Arial,40,&H00FFFFFF,&H000000FF,&H00141414,&H90000000,-1,0,0,0,100,100,0,0,1,3,0,2,55,55,300,1
Style: Editorial,Arial,34,&H00FFFFFF,&H000000FF,&H00141414,&H90000000,0,0,0,0,100,100,0,0,1,3,0,2,55,55,135,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    duration=end-start
    events=[f"Dialogue: 0,0:00:00.00,{ass_time(min(5,duration))},Hook,,0,0,0,,{lines(meta['title'],28)}"]
    words=meta["commentary"].split()
    if len(words)>duration*3:
        raise ValueError("Editorial commentary is too long to read at this clip duration")
    chunks=[" ".join(words[i:i+10]) for i in range(0,len(words),10)]
    # Editorial copy remains prominent through the video, not merely a watermark.
    for i,chunk in enumerate(chunks):
        a=duration*i/len(chunks); b=duration*(i+1)/len(chunks)
        events.append(f"Dialogue: 1,{ass_time(a)},{ass_time(b)},Editorial,,0,0,0,,{lines(chunk,31)}")
    for a,b,t in clips:
        if a>=end or b<=start: continue
        events.append(f"Dialogue: 0,{ass_time(max(0,a-start))},{ass_time(min(duration,b-start))},Caption,,0,0,0,,{lines(t,32)}")
    path.write_text(head+"\n".join(events)+"\n",encoding="utf-8")

def render(source, meta, output, transcribe=True):
    info=probe(source)
    total=float(info["format"]["duration"])
    if not math.isfinite(total) or total < 15:
        raise ValueError("Source must be at least 15 seconds")
    duration=min(float(meta.get("duration") or 45),total)
    has_audio=any(x.get("codec_type")=="audio" for x in info["streams"])
    keep_audio=meta.get("keep_audio") is True and meta.get("audio_authorized") is True and has_audio
    clips=segments(source,meta.get("language")) if keep_audio and transcribe else []
    start=float(meta["start"]) if meta.get("start") is not None else choose_segment(clips,duration,total)
    if start+duration>total+0.01: raise ValueError("Requested clip exceeds source duration")
    output.parent.mkdir(parents=True,exist_ok=True)
    working=output.parent
    subs=working/(output.stem+".ass")
    make_subs(subs,meta,clips,start,start+duration)
    filt=f"scale=720:1280:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=720:1280:(ow-iw)/2:(oh-ih)/2:color=0x111827,setsar=1,subtitles={subs.name}"
    cmd=["ffmpeg","-nostdin","-hide_banner","-v","error","-y","-ss",str(start),"-i",str(source.resolve()),"-t",str(duration),"-map","0:v:0","-vf",filt,"-c:v","libx264","-preset","veryfast","-crf","23","-pix_fmt","yuv420p","-r","30"]
    if keep_audio: cmd+=["-map","0:a:0","-c:a","aac","-b:a","128k","-af","loudnorm=I=-16:TP=-1.5:LRA=11"]
    else: cmd+=["-an"]
    temp=working/(output.stem+".partial.mp4")
    try:
        run(cmd+["-movflags","+faststart",str(temp.resolve())],cwd=working)
        p=probe(temp); video=next(s for s in p["streams"] if s["codec_type"]=="video")
        if video["width"]!=720 or video["height"]!=1280 or not 14.5<=float(p["format"]["duration"])<=60.2:
            raise ValueError("Output quality check failed")
        temp.replace(output)
    finally:
        temp.unlink(missing_ok=True); subs.unlink(missing_ok=True)
    return {"duration":float(p["format"]["duration"]),"sha256":digest(output),"start":start,"captions":bool(clips),"audio":keep_audio}

def description(m):
    return f"{m['commentary']}\n\nSource: {m['creator']} {m.get('source_url','')}\nLicense: {m.get('license_name',m['rights'])} {m.get('license_url','')}\nEdits: vertical framing, original commentary and captions.\n#Shorts"
