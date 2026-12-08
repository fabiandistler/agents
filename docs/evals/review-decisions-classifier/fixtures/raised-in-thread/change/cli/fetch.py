"""Download the day's price list from the supplier."""

import argparse
import urllib.request


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(prog="fetch")
    cli.add_argument("url")
    cli.add_argument("--retries", type=int, default=0, help="retries after a failed download")
    return cli


def fetch(url: str, retries: int) -> bytes:
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:  # noqa: S310
                return response.read()
        except OSError:
            if attempt == retries:
                raise
    raise AssertionError("unreachable")
