"""Emit the pinned coding criteria, then the extra sources in argv, as a step output.

Rework, Conflict merge and the implementer (which adds the tdd skill) run it.
"""

import sys
from uuid import uuid4

from factory_prompt import CODING_CRITERIA_SOURCES, read_criteria


def main() -> None:
    criteria = read_criteria(*CODING_CRITERIA_SOURCES, *sys.argv[1:])
    delimiter = uuid4().hex
    print(f"criteria<<{delimiter}\n{criteria}{delimiter}")


if __name__ == "__main__":
    main()
