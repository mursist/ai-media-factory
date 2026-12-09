import unittest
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
    def test_roles(self):
        self.assertEqual(len(worker.TASKS),8)

if __name__=="__main__":
    unittest.main()
