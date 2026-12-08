"""Copy new orders from the shop into the warehouse."""

import argparse


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(prog="sync")
    cli.add_argument("--retries", type=int, default=3, help="retries after a failed call")
    return cli
