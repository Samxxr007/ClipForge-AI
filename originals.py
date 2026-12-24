"""Finite, original educational starter stories with locally drawn silent diagrams.
No third-party footage, audio, artwork or model requests. Always require review.
"""
import argparse
import json
import os
from pathlib import Path
import engine

# Each entry has a unique diagram, a human-readable editorial script and a topic.
# These explain general filmmaking/comics techniques, not claims about a specific work.
STORIES = (
    ("panel-gutter", "Comic lore", "The space between comic panels tells a story",
     "The empty space between comic panels is called a gutter. A character can reach for a door in one panel and appear outside in the next. The reader connects those moments. The gap is an editing decision, not wasted space.", "B83D4B", [(88,295,236,330),(396,295,236,330),(304,391,100,14)]),
    ("match-cut", "Cinema secrets", "Why a match cut feels so satisfying",
     "A match cut links two shots through a shared visual form or movement. Imagine a bright square in one shot followed by a window of the same shape. The connection can bridge different places or ideas without needing spoken explanation.", "E5B76D", [(85,275,235,235),(400,275,235,235),(305,365,110,16)]),
    ("negative-space", "Movie commentary", "Empty space can change a film scene",
     "Negative space is the area surrounding a subject within the frame. Placing someone far to one side can make the empty area feel important. Depending on context, it may suggest isolation or anticipation. Composition invites interpretation before any dialogue arrives.", "62B7BA", [(82,275,556,350),(120,380,70,115),(225,325,360,250)]),
    ("panel-size", "Comic lore", "Why comic panels change size",
     "A large comic panel can invite the reader to pause and absorb an image. A sequence of smaller panels can divide an action into distinct moments. Panel size does not dictate a universal reading speed, but it helps shape emphasis and rhythm.", "D49A55", [(85,255,550,200),(85,485,164,135),(278,485,164,135),(471,485,164,135)]),
    ("eyeline", "Cinema secrets", "How an eyeline cut connects two shots",
     "A film can show a person looking offscreen, then cut to what they appear to see. The audience connects the two images as a relationship. That visual link can reveal a discovery, redirect attention or suggest a reaction without spelling it out.", "A38FC8", [(85,258,235,300),(400,258,235,300),(307,408,110,16)]),
    ("visual-hierarchy", "Comic lore", "Where does your eye go first?",
     "Visual hierarchy guides attention through contrast, size, placement and surrounding space. In a comic panel, one bold shape among smaller quiet shapes can become the focus. The artist can guide the reading experience without requiring arrows or extra exposition.", "D76C7D", [(88,285,530,340),(165,340,75,70),(275,390,160,145),(470,345,75,70)]),
    ("close-up", "Movie commentary", "Why filmmakers cut to a close-up",
     "A close-up can make a small expression or object occupy much more of the frame. Changing scale changes what the viewer notices. A close-up does not automatically create emotion; the surrounding action and the audience's understanding give the detail meaning.", "6BAAD3", [(92,255,230,315),(395,255,235,315),(449,315,128,145)]),
    ("shot-reverse", "Cinema secrets", "How movies build a conversation without a wide shot",
     "Shot and reverse shot often alternate between people in a conversation. The edits can direct attention to a speaker or a listener's reaction. A silent response can become the important moment when the camera chooses to stay with the listener.", "B6B86B", [(88,270,235,320),(397,270,235,320),(155,360,90,110),(470,360,90,110)]),
)

def seed(inbox, count=1):
    """Prepare at most count unseen stories; existing source manifests are never overwritten."""
    if not 1 <= count <= len(STORIES): raise ValueError("Invalid starter batch count")
    inbox=Path(inbox); inbox.mkdir(parents=True,exist_ok=True)
    results=[]
    for slug,category,title,comment,accent,boxes in STORIES:
        stem="original-"+slug
        manifest=inbox/(stem+".json"); video=inbox/(stem+".mp4")
        if manifest.exists() or video.exists(): continue
        partial=inbox/(stem+".partial.mp4"); tmp=inbox/(stem+".tmp")
        # Original geometric illustrations, with sequential visual emphasis.
        filters=["drawbox=x=40:y=225:w=640:h=465:color=0x18202B:t=fill",
                 "drawbox=x=45:y=230:w=630:h=455:color=0x344052:t=2",
                 "drawbox=x=50:y=745:w=620:h=4:color=0x"+accent+":t=fill"]
        for i,(x,y,w,h) in enumerate(boxes):
            filters.append(f"drawbox=x={x}:y={y}:w={w}:h={h}:color=0x627186:t=4")
            start=24*i/len(boxes); end=24*(i+1)/len(boxes)
            filters.append(f"drawbox=x={x}:y={y}:w={w}:h={h}:color=0x{accent}:t=fill:enable='between(t,{start:.3f},{end:.3f})'")
        m={"file":video.name,"title":title,"category":category,"creator":"Canon Unfold — original editorial graphics","rights":"owned","rights_evidence":"Locally drawn original geometric diagrams and original editorial text; no third-party assets or audio.","commercial_edit_distribution":True,"commentary":comment,"keep_audio":False,"audio_authorized":False,"duration":24,"editorial_preapproved":False,"auto_approve":False,"discovery_origin":"original_starter"}
        engine.validate(m)
        try:
            engine.run(["ffmpeg","-nostdin","-v","error","-y","-f","lavfi","-i","color=c=0x10151E:s=720x1280:r=24","-t","24","-vf",",".join(filters),"-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p","-an",str(partial.resolve())],timeout=180)
            video.parent.mkdir(exist_ok=True)
            partial.replace(video)
            tmp.write_text(json.dumps(m,indent=2,ensure_ascii=False),encoding="utf-8")
            tmp.replace(manifest)
            results.append(manifest)
        finally:
            partial.unlink(missing_ok=True); tmp.unlink(missing_ok=True)
        if len(results)>=count: break
    return results

if __name__=="__main__":
    parser=argparse.ArgumentParser(description="Prepare original silent explainer videos for manual review.")
    parser.add_argument("--count",type=int,default=2)
    parser.add_argument("--inbox",type=Path,default=Path(os.getenv("CLIPFORGE_INBOX",str(Path(__file__).resolve().parent/"inbox"))))
    args=parser.parse_args()
    results=seed(args.inbox,args.count)
    print(f"Prepared {len(results)} original starter source(s). Review is required after rendering.")
