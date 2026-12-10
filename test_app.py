import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

from app import Handler, ThreadingHTTPServer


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

    def test_root(self):
        with urlopen(self.base + "/", timeout=3) as response:
            self.assertEqual(json.load(response), {"service": "health-api"})

    def test_health(self):
        with urlopen(self.base + "/healthz", timeout=3) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.load(response), {"status": "ok"})

    def test_missing(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base + "/missing", timeout=3)
        with error.exception as response:
            self.assertEqual(response.code, 404)
