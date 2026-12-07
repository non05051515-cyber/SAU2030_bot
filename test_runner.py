import os
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

import runner


class RailwayHealthcheckTests(unittest.TestCase):
    def setUp(self):
        self.previous_port = os.environ.get("PORT")
        os.environ["PORT"] = "0"
        self.server = runner._start_health_server()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        if self.previous_port is None:
            os.environ.pop("PORT", None)
        else:
            os.environ["PORT"] = self.previous_port

    def test_health_endpoint_returns_ok(self):
        with urlopen(self.base_url + "/health?probe=railway", timeout=2) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(), b"ok\n")

    def test_unknown_path_returns_404(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base_url + "/", timeout=2)
        self.assertEqual(error.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
