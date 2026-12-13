import json,unittest
from studio_flow import plan_from_text,potential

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
