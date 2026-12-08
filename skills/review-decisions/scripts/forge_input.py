"""The error a failed forge read raises, and the field check for --from-json evidence.

gather_inputs.py and discussion.py share both, so an invalid field reads the same
in every unchecked reason.
"""

from __future__ import annotations

from typing import Any


class ForgeError(Exception):
    """A forge CLI is missing or a call failed; the message names which."""


def json_field(record: Any, name: str, expected: type | tuple[type, ...]) -> Any:
    if not isinstance(record, dict) or name not in record or not isinstance(record[name], expected):
        raise ForgeError(f"missing or invalid {name} field in --from-json")
    value = record[name]
    # bool is a subclass of int; no --from-json field takes true or false.
    if isinstance(value, bool):
        raise ForgeError(f"missing or invalid {name} field in --from-json")
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as err:
            raise ForgeError(f"invalid Unicode in {name} field in --from-json") from err
    return value
