import json,unittest
from studio_flow import plan_from_text,potential,scene_gallery,release_permission
from decimal import Decimal
from datetime import datetime,timezone,timedelta

def sample():
    return {"title":"Tiny pencil","description":"Original AI-generated fictional short","potential":"Sınırlı örneklem; kesin tahmin yok.","narration":"","scenes":[{"duration":5,"prompt":"A tiny adult worker in a blue uniform lifts a yellow pencil."} for _ in range(4)]}

class StudioFlowTests(unittest.TestCase):
    def test_valid_plan(self):
        self.assertEqual(len(plan_from_text(json.dumps(sample()))["scenes"]),4)
    def test_bad_duration(self):
        x=sample();x["scenes"][0]["duration"]=10
        with self.assertRaises(ValueError):plan_from_text(json.dumps(x))
    def test_bad_prompt(self):
        x=sample();x["scenes"][0]["prompt"]="--bad"+("x"*50)
        with self.assertRaises(ValueError):plan_from_text(json.dumps(x))
    def test_empty_data(self):
        self.assertIsNone(potential({"videos":[]})["median_views_per_day"])
    def test_median_not_prediction(self):
        self.assertEqual(potential({"videos":[{"average_views_per_day":10},{"average_views_per_day":30}]})["median_views_per_day"],20)

    def test_scene_gallery_shows_partial_downloads(self):
        a,b="a"*32,"b"*32
        now=datetime.now(timezone.utc)
        rows=[(a,1,"downloaded",Decimal("7.500"),True),(b,2,"submitted",Decimal("7.500"),True)]
        meta={a:(now,now,now+timedelta(seconds=70),"wan3_0",None,"<untrusted>"),b:(now,now,None,"wan3_0",None,"second")}
        html=scene_gallery(rows,meta)
        self.assertIn("1/2 hazır",html)
        self.assertIn("/studio/clip/"+a+"?download=true",html)
        self.assertNotIn("/studio/clip/"+b,html)
        self.assertIn("1 dk 10 sn",html)
        self.assertIn("data-elapsed-from",html)
        self.assertIn("&lt;untrusted&gt;",html)
        self.assertIn("15 kredi rezerve",html)
    def test_empty_scene_gallery(self):
        self.assertEqual(scene_gallery([],{}),"")

    def test_shared_visual_bible_repeats_in_each_scene(self):
        plan=sample()
        plan["visual_bible"]="An adult builder wearing a red jacket, brown boots, same snowy clearing and same cedar shelter."
        validated=plan_from_text(json.dumps(plan))
        self.assertEqual(validated["visual_bible"],plan["visual_bible"])
        self.assertTrue(all(plan["visual_bible"] in scene["prompt"] for scene in validated["scenes"]))
        self.assertNotIn("previous frame",validated["scenes"][0]["prompt"])
        self.assertIn("previous frame",validated["scenes"][1]["prompt"])
    def test_invalid_visual_bible(self):
        plan=sample();plan["visual_bible"]="x"*651
        with self.assertRaises(ValueError):plan_from_text(json.dumps(plan))

    def test_public_release_requires_explicit_scope_and_enable(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        cid="UC"+"A"*22
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/(cid+".json")
            path.write_text(json.dumps({"scopes":["https://www.googleapis.com/auth/youtube.force-ssl"]}))
            with patch.dict("os.environ",{"YOUTUBE_TOKEN_DIR":td},clear=True):
                self.assertFalse(release_permission(cid))
            with patch.dict("os.environ",{"YOUTUBE_TOKEN_DIR":td,"YOUTUBE_PUBLIC_ENABLED":"true"},clear=True):
                self.assertTrue(release_permission(cid))
                self.assertFalse(release_permission("../escape"))
                path.write_text(json.dumps({"scopes":["https://www.googleapis.com/auth/youtube.upload"]}))
                self.assertFalse(release_permission(cid))
