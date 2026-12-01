"""Exercise shareable catalogue filters in a locally installed Chrome browser."""

import shutil
import subprocess
import tempfile
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from build_site import build_site


class CatalogueFilterTests(unittest.TestCase):
    def test_share_edit_and_reset(self):
        chrome = shutil.which("google-chrome")
        if chrome is None:
            self.skipTest("requires Google Chrome")
        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory) / "site"
            build_site(site)
            shutil.copyfile(Path(__file__).with_name("test_site_filters.html"), site / "test.html")
            handler = partial(SimpleHTTPRequestHandler, directory=str(site))
            with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    browser = subprocess.run(  # noqa: S603 - fixed flags and a loopback test page
                        [
                            chrome,
                            "--headless",
                            "--disable-background-networking",
                            f"--user-data-dir={directory}/browser",
                            "--dump-dom",
                            f"http://127.0.0.1:{server.server_port}/test.html",
                        ],
                        check=True,
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                finally:
                    server.shutdown()
                    thread.join()
            self.assertIn("<output>passed</output>", browser.stdout, browser.stdout)
