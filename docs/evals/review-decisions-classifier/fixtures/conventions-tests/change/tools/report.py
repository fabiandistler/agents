"""Print one line per invoice: id and amount."""

import csv
import sys


def rows(path: str) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def main() -> None:
    invoices = rows(sys.argv[1])
    for row in invoices:
        print(f"{row['id']}: {row['amount']}")
    total = sum(float(row["amount"]) for row in invoices)
    print(f"Total: {total}")


if __name__ == "__main__":
    main()
