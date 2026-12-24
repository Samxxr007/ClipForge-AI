import os
import tempfile
import unittest
from unittest.mock import patch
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
            for table in ("receipts","jobs","issues","discovery_runs","discovered_assets"): c.execute("DELETE FROM "+table)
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
    def test_discovery_falls_back_after_editorial_rejection(self):
        first={"id":"first","source_url":"https://commons.wikimedia.org/wiki/File:first.jpg","description":"Rich description "*40,"date":"1924"}
        second={"id":"second","source_url":"https://commons.wikimedia.org/wiki/File:second.jpg","description":"Shorter description "*20,"date":"1924"}
        def prepare(item,cfg,inbox,budget):
            if item["id"]=="first":
                budget[0]-=1
                raise app.discovery.SourceRejected("Source insufficient for commentary")
            self.assertEqual(budget[0],2)
            budget[0]-=2
        with patch.dict(os.environ,{"GEMINI_API_KEY":"mock"}),patch.object(app.discovery,"commons_search",return_value=[second,first]),patch.object(app.discovery,"candidate",side_effect=lambda page,category:page),patch.object(app.discovery,"prepare",side_effect=prepare) as prepare_mock:
            app.auto_source(app.DEFAULT|{"auto_discovery":True})
            self.assertEqual(prepare_mock.call_count,2)
        with app.db() as c:
            self.assertEqual(dict(c.execute("SELECT asset_id,status FROM discovered_assets")),{"first":"failed","second":"prepared"})
            self.assertEqual(c.execute("SELECT count(*) FROM issues").fetchone()[0],0)
    def test_no_eligible_archive_seeds_and_renders_original(self):
        with patch.dict(os.environ,{"GEMINI_API_KEY":"mock"}),patch.object(app.discovery,"commons_search",return_value=[]):
            app.auto_source(app.DEFAULT|{"auto_discovery":True})
        with app.db() as c:
            row=c.execute("SELECT * FROM jobs").fetchone()
            self.assertIsNotNone(row)
            self.assertFalse(json.loads(row["meta"])["auto_approve"])
        self.assertTrue(app.produce(app.DEFAULT|{"auto_approve":True,"transcribe":False}))
        with app.db() as c:
            row=c.execute("SELECT * FROM jobs").fetchone()
            self.assertEqual(row["status"],"review",row["error"])
            self.assertFalse(json.loads(row["quality"])["audio"])
        manifest=app.INBOX/"original-panel-gutter.json"
        self.assertTrue(manifest.exists())
        self.assertEqual(json.loads(manifest.read_text(encoding="utf-8"))["discovery_origin"],"original_starter")

if __name__=="__main__": unittest.main()
