"""Exercise shareable catalogue filters in a locally installed Chrome browser."""

import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from build_site import build_site

# A CI run timed out with no request reaching the server: Chrome stalled during
# startup, before it navigated. Only that case is retried; a page that loads and
# then hangs still fails on the first attempt.
STARTUP_ATTEMPTS = 2


class CatalogueFilterTests(unittest.TestCase):
    def test_share_edit_and_reset(self):
        chrome = shutil.which("google-chrome")
        if chrome is None:
            self.skipTest("requires Google Chrome")
        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory) / "site"
            build_site(site)
            shutil.copyfile(Path(__file__).with_name("test_site_filters.html"), site / "test.html")
            page_requested = threading.Event()
            handler = partial(_RecordingHandler, page_requested, directory=str(site))
            with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    dom = dump_dom(
                        [chrome, "--headless", "--disable-background-networking"],
                        f"http://127.0.0.1:{server.server_port}/test.html",
                        Path(directory),
                        page_requested,
                    )
                finally:
                    server.shutdown()
                    thread.join()
            self.assertIn("<output>passed</output>", dom, dom)


class DumpDomRetryTests(unittest.TestCase):
    def test_retries_a_browser_that_never_requested_the_page(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "started"
            # The first launch hangs like a stalled Chrome; the second prints the DOM.
            stub = [
                sys.executable,
                "-c",
                (
                    f"import pathlib, time\nm = pathlib.Path({str(marker)!r})\n"
                    "if not m.exists():\n    m.touch()\n    time.sleep(30)\nprint('<html></html>')"
                ),
            ]
            dom = dump_dom(stub, "unused", Path(directory), threading.Event(), timeout=1)
        self.assertEqual(dom.strip(), "<html></html>")

    def test_does_not_retry_a_browser_that_hangs_after_loading(self):
        page_requested = threading.Event()
        page_requested.set()
        with tempfile.TemporaryDirectory() as directory:
            launches = Path(directory) / "launches"
            # Every launch records itself, then hangs like Chrome after loading the page.
            stub = [
                sys.executable,
                "-c",
                (
                    f"import pathlib, time\nm = pathlib.Path({str(launches)!r})\n"
                    "with m.open('a') as f:\n    f.write('launch\\n')\ntime.sleep(30)"
                ),
            ]
            with self.assertRaises(subprocess.TimeoutExpired):
                dump_dom(stub, "unused", Path(directory), page_requested, timeout=1)
            launch_count = len(launches.read_text().splitlines())
        self.assertEqual(launch_count, 1)


def dump_dom(browser, url, directory, page_requested, timeout=30):
    """Return the DOM Chrome dumps for url, retrying a launch that never reached the server."""
    for attempt in range(1, STARTUP_ATTEMPTS):
        try:
            return _run_browser(browser, url, directory / f"browser-{attempt}", timeout)
        except subprocess.TimeoutExpired:
            if page_requested.is_set():
                raise
    return _run_browser(browser, url, directory / f"browser-{STARTUP_ATTEMPTS}", timeout)


def _run_browser(browser, url, profile, timeout):
    # A fresh profile per attempt: a killed browser may leave its lock behind.
    return subprocess.run(  # noqa: S603 - fixed flags and a loopback test page
        [*browser, f"--user-data-dir={profile}", "--dump-dom", url],
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    ).stdout


class _RecordingHandler(SimpleHTTPRequestHandler):
    def __init__(self, page_requested, *args, **kwargs):
        self.page_requested = page_requested
        super().__init__(*args, **kwargs)

    def do_GET(self):
        self.page_requested.set()
        super().do_GET()
