"""Emit the pinned coding criteria for Rework and Conflict merge."""

from uuid import uuid4

from factory_prompt import CODING_CRITERIA_SOURCES, read_criteria


def main() -> None:
    criteria = read_criteria(*CODING_CRITERIA_SOURCES)
    delimiter = uuid4().hex
    print(f"criteria<<{delimiter}\n{criteria}{delimiter}")


if __name__ == "__main__":
    main()
