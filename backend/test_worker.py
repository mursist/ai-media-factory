import unittest,json,io,urllib.error
from unittest.mock import patch
import worker

class WorkerTests(unittest.TestCase):
    def test_disabled(self):
        with patch.dict("os.environ", {"WORKER_ENABLED":"false"},clear=True):
            self.assertFalse(worker.tick())
    def test_missing_credentials(self):
        with patch.dict("os.environ",{},clear=True):
            with self.assertRaises(RuntimeError):
                worker.run_task("NOVA","test","YouTube","English")
    def test_director_413_reduces_request(self):
        calls=[]
        def provider(req,timeout):
            body=json.loads(req.data)
            calls.append(body)
            if len(calls)==1:raise urllib.error.HTTPError(req.full_url,413,"too large",{},None)
            return io.BytesIO(b'{"choices":[{"message":{"content":"{}"}}]}')
        with patch.dict("os.environ",{"LLM_API_KEY":"test","LLM_MODEL":"openai/gpt-oss-20b"},clear=True),patch("worker.urllib.request.urlopen",side_effect=provider):
            self.assertEqual(worker.run_task("DIRECTOR","Test","YouTube","English",context={a:"x"*9000 for a in worker.TASKS}),"{}")
        self.assertEqual(len(calls),2)
        self.assertLess(len(calls[1]["messages"][1]["content"]),len(calls[0]["messages"][1]["content"]))
        self.assertLess(calls[1]["max_completion_tokens"],calls[0]["max_completion_tokens"])
        self.assertEqual(calls[0]["reasoning_effort"],"low")
    def test_roles(self):
        self.assertEqual(set(worker.TASKS)-{'IDEA'},set(worker.planner.ORDER))
        self.assertIn('IDEA',worker.TASKS)

if __name__=="__main__":
    unittest.main()
