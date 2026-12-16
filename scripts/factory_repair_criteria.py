"""Emit the pinned coding criteria for Rework and Conflict merge."""

from uuid import uuid4

from factory_prompt import read_criteria


def main() -> None:
    criteria = read_criteria(
        "instructions/20-coding-standards.md",
        "instructions/25-module-design.md",
        "instructions/30-python.md",
        "instructions/40-r.md",
        "instructions/45-shell-scripts.md",
        "instructions/50-dev-practices.md",
        "instructions/55-bug-fixing.md",
        "instructions/60-code-comments.md",
    )
    delimiter = uuid4().hex
    print(f"criteria<<{delimiter}\n{criteria}{delimiter}")


if __name__ == "__main__":
    main()
