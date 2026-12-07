"""Print one line per invoice: id and amount."""

import csv
import sys


def rows(path: str) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def main() -> None:
    for row in rows(sys.argv[1]):
        print(f"{row['id']}: {row['amount']}")


if __name__ == "__main__":
    main()
