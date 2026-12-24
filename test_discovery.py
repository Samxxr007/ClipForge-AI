import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
import json
import subprocess
import discovery
import engine

def page(license="CC BY 4.0",mime="image/jpeg",desc="A historic director at a film camera in an outdoor setting, 1924.",url="https://upload.wikimedia.org/wikipedia/commons/example.jpg"):
    values={"LicenseShortName":license,"LicenseUrl":"https://creativecommons.org/licenses/by/4.0/","Artist":"Archive photographer","ImageDescription":desc,"ObjectName":"Historical film set","DateTimeOriginal":"1924"}
    return {"title":"File:historical.jpg","pageid":42,"imageinfo":[{"url":url,"descriptionurl":"https://commons.wikimedia.org/wiki/File:historical.jpg","mime":mime,"size":1234,"sha1":"abc","extmetadata":{k:{"value":v} for k,v in values.items()}}]}

class DiscoveryTests(unittest.TestCase):
    def test_license_and_url_gates(self):
        self.assertTrue(discovery.candidate(page(),"Cinema secrets"))
        for lic in ("CC BY-SA 4.0","CC BY-NC 4.0","Unknown"):
            self.assertIsNone(discovery.candidate(page(license=lic),"Cinema secrets"))
        self.assertIsNone(discovery.candidate(page(url="http://localhost/file"),"Cinema secrets"))
        self.assertIsNone(discovery.candidate(page(mime="video/webm"),"Movie commentary"))
        self.assertIsNone(discovery.candidate(page(license="Public domain",mime="video/webm",desc="A silent film with modern music added."),"Movie commentary"))
    def test_asset_to_manifest_and_render(self):
        item=discovery.candidate(page(),"Cinema secrets")
        draft={"title":"A look at the early film camera","commentary":"The historical image invites us to notice the camera and outdoor setting. Rather than treating the equipment as mere background, consider how the filmmaker's environment becomes part of the visual story."}
        def fake_fetch(item,path):
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=blue:s=320x180","-frames:v","1","-threads","1",str(path)],check=True)
        with tempfile.TemporaryDirectory() as d, patch("discovery.gemini",side_effect=[draft,{"approved":True}]), patch("discovery.fetch_asset",side_effect=fake_fetch):
            folder=Path(d); result=discovery.prepare(item,{"auto_discovery_approve":True},folder)
            self.assertTrue(result["auto_approve"])
            manifest=next(folder.glob("*.json")); meta,source=engine.read_source(manifest,folder)
            self.assertIn("creativecommons.org/licenses/by/4.0",engine.description(meta))
            quality=engine.render(source,meta,folder/"final.mp4",False)
            self.assertFalse(quality["audio"])
            self.assertTrue((folder/"final.mp4").exists())
    def test_editorial_rejection(self):
        item=discovery.candidate(page(),"Cinema secrets")
        with patch("discovery.gemini",side_effect=[{"title":"A valid short heading","commentary":" ".join(["word"]*30)},{"approved":False}]):
            self.assertFalse(discovery.draft(item,{})[2])
    def test_draft_retries_length_once_and_screens(self):
        item=discovery.candidate(page(),"Cinema secrets")
        valid={"title":"A valid short heading","commentary":" ".join(["word"]*40)}
        with patch("discovery.gemini",side_effect=[{"title":"Short","commentary":"Too short"},valid,{"approved":True}]) as model:
            self.assertEqual(discovery.draft(item,{}),(valid["title"],valid["commentary"],True))
            self.assertEqual(model.call_count,3)
    def test_invalid_draft_still_rejected(self):
        item=discovery.candidate(page(),"Cinema secrets")
        with patch("discovery.gemini",return_value={"title":"Short","commentary":"Too short"}) as model:
            with self.assertRaisesRegex(ValueError,"after 2 attempts"):
                discovery.draft(item,{})
            self.assertEqual(model.call_count,2)
    def test_insufficient_source_not_retried(self):
        item=discovery.candidate(page(),"Cinema secrets")
        with patch("discovery.gemini",return_value={"reject":True}) as model:
            with self.assertRaisesRegex(ValueError,"Source insufficient"):
                discovery.draft(item,{})
            self.assertEqual(model.call_count,1)
    def test_budget_shared_across_candidates(self):
        item=discovery.candidate(page(),"Cinema secrets")
        budget=[3]
        valid={"title":"A valid short heading","commentary":" ".join(["word"]*40)}
        with patch("discovery.gemini",side_effect=[{"reject":True},valid,{"approved":True}]) as model:
            with self.assertRaises(discovery.SourceRejected): discovery.draft(item,{},budget)
            self.assertTrue(discovery.draft(item,{},budget)[2])
            self.assertEqual(budget,[0]); self.assertEqual(model.call_count,3)
    def test_rank_richer_metadata(self):
        self.assertGreater(discovery.source_rank({"description":"Many documented details "*20,"date":"1924"}),discovery.source_rank({"description":"An archive image"}))

if __name__=="__main__": unittest.main()
