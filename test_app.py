import json
import os
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

from app import Handler, ThreadingHTTPServer, route


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def test_root_contract_is_unchanged(self):
        with urlopen(self.base + "/", timeout=3) as response:
            self.assertEqual(json.load(response), {"service": "health-api"})

    def test_health_contract_is_unchanged(self):
        with urlopen(self.base + "/healthz", timeout=3) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.load(response), {"status": "ok"})

    def test_identity_reports_runtime(self):
        with patch.dict(os.environ, {"POD_NAME": "pod-a", "POD_NAMESPACE": "demo", "NODE_NAME": "node-a", "APP_VERSION": "test", "KUBE_DEMO_SIMULATE": ""}, clear=False):
            status, payload = route("/api/identity?cache-bust=1")
        self.assertEqual(status, 200)
        self.assertEqual(payload["pod"], "pod-a")
        self.assertEqual(payload["namespace"], "demo")
        self.assertEqual(payload["node"], "node-a")
        self.assertFalse(payload["simulated"])

    def test_dashboard_is_html(self):
        with urlopen(self.base + "/dashboard", timeout=3) as response:
            body = response.read().decode()
            self.assertEqual(response.status, 200)
            self.assertIn("text/html", response.headers["Content-Type"])
            self.assertIn("Live traffic laboratory", body)
            self.assertIn("Launch bounded burst", body)
            self.assertIn("Replay failed release", body)

    def test_replay_serves_recorded_events_and_requests(self):
        with urlopen(self.base + "/api/rollback-replay", timeout=3) as response:
            replay = json.load(response)
            self.assertEqual(response.headers.get_content_type(), "application/json")
        self.assertEqual(replay["schemaVersion"], 1)
        self.assertTrue(replay["source"]["runId"].isdigit())
        self.assertEqual([event["kind"] for event in replay["events"]],
                         ["upgrade", "readiness", "rollback", "restored"])
        self.assertEqual(replay["requests"][0]["atMs"], 0)
        self.assertGreaterEqual(replay["requests"][-1]["atMs"], replay["events"][-1]["atMs"])
        self.assertTrue(all(left["atMs"] < right["atMs"]
                            for left, right in zip(replay["requests"], replay["requests"][1:])))

    def test_missing(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base + "/missing", timeout=3)
        with error.exception as response:
            self.assertEqual(response.code, 404)


if __name__ == "__main__":
    unittest.main()
