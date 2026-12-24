import os
import tempfile
import unittest
from pathlib import Path
import json
import subprocess
import engine

TEMP=tempfile.TemporaryDirectory()
os.environ["CLIPFORGE_STATE"]=str(Path(TEMP.name)/"state")
os.environ["CLIPFORGE_INBOX"]=str(Path(TEMP.name)/"inbox")
import app

class StudioTests(unittest.TestCase):
    def setUp(self):
        app.init()
        with app.db() as c:
            for table in ("receipts","jobs","issues"): c.execute("DELETE FROM "+table)
        for f in app.INBOX.iterdir(): f.unlink()
        for f in app.OUT.iterdir(): f.unlink()
        self.meta={"file":"owned.mp4","title":"Original test video","category":"AI and technology","creator":"Test author","rights":"owned","rights_evidence":"Synthetic silent test fixture","commercial_edit_distribution":True,"commentary":"This original editorial commentary demonstrates the caption and review workflow without relying on any third party material.","keep_audio":False,"duration":15,"editorial_preapproved":True,"auto_approve":True}
    def test_rights_required(self):
        m=self.meta|{"commercial_edit_distribution":False}
        with self.assertRaises(ValueError): engine.validate(m)
        with self.assertRaises(ValueError): engine.validate(self.meta|{"editorial_preapproved":False})
        with self.assertRaises(ValueError): engine.validate(self.meta|{"keep_audio":True})
    def test_render_dedupe_review_and_schedule(self):
        source=app.INBOX/"owned.mp4"
        subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=blue:s=640x360:r=15","-t","16","-c:v","libx264","-pix_fmt","yuv420p",str(source)],check=True)
        for name in ("a.json","b.json"): (app.INBOX/name).write_text(json.dumps(self.meta))
        app.discover()
        with app.db() as c: self.assertEqual(c.execute("SELECT count(*) FROM jobs").fetchone()[0],1)
        cfg=app.DEFAULT|{"auto_approve":True,"transcribe":False}
        self.assertTrue(app.produce(cfg))
        with app.db() as c: row=c.execute("SELECT * FROM jobs").fetchone()
        self.assertEqual(row["status"],"approved",row["error"])
        self.assertEqual(json.loads(row["quality"])["sha256"],engine.digest(app.OUT/f"{row['id']}.mp4"))
        app.enqueue_approved(cfg|{"auto_publish":True,"platforms":["youtube"]})
        with app.db() as c: row=c.execute("SELECT * FROM jobs").fetchone()
        self.assertEqual(row["status"],"scheduled")
        self.assertIsNotNone(row["scheduled"])
        self.assertFalse(app.produce(cfg))
    def test_traversal_refused(self):
        manifest=app.INBOX/"bad.json"; manifest.write_text(json.dumps(self.meta|{"file":"../owned.mp4"}))
        app.discover()
        with app.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM jobs").fetchone()[0],0)
            self.assertEqual(c.execute("SELECT count(*) FROM issues").fetchone()[0],1)

if __name__=="__main__": unittest.main()
