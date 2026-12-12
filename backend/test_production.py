import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
from captions import timestamp,to_srt
from research import research
from production import build

class ProductionTests(unittest.TestCase):
    def test_timestamp(self):
        self.assertEqual(timestamp(61.234),"00:01:01,234")
    def test_srt(self):
        s=to_srt([{"start":3,"end":4,"text":" Second "},{"start":0,"end":1.5,"text":"First"},{"start":2,"end":1,"text":"invalid"}])
        self.assertEqual(s,"1\n00:00:00,000 --> 00:00:01,500\nFirst\n\n2\n00:00:03,000 --> 00:00:04,000\nSecond\n")
    def test_no_review_no_build(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"m.json";p.write_text('{"reviewed":false}')
            with self.assertRaises(ValueError):build(p)
    @patch("research.request")
    @patch.dict("os.environ",{"YOUTUBE_DATA_API_KEY":"fake"})
    def test_research_no_results(self,req):
        req.return_value={"items":[]}
        self.assertEqual(research("cabins")["videos"],[])
        self.assertEqual(req.call_count,1)

if __name__=="__main__":unittest.main()
