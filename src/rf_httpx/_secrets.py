"""Credentials in arguments: Robot ``Secret`` objects, ``$VAR`` and ``%ENV`` placeholders."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from typing import Any

from robot.api.types import Secret
from robot.libraries.BuiltIn import BuiltIn
from robot.running import EXECUTION_CONTEXTS

_PLACEHOLDER = re.compile(r"[$%][A-Za-z_]\w*")


def reveal(value: Any) -> Any:
    """The text inside a Robot ``Secret``, through dictionaries and lists; anything else as is."""
    if isinstance(value, Secret):
        return value.value
    if isinstance(value, Mapping):
        return {key: reveal(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [reveal(item) for item in value]
    return value


def resolve_secret(value: Any) -> Any:
    """A credential argument as plain text, however the suite wrote it.

    - ``$TOKEN`` (no braces) names a variable. Robot logs the name, not the value, so the secret
      stays out of the log; the variable may hold plain text or a ``Secret``.
    - ``%TOKEN`` names an environment variable, resolved the same way.
    - A ``Secret`` object, or ordinary text such as ``${TOKEN}``, is used as given.

    A name that cannot be found is an error: sending the literal text ``$TOKEN`` as a credential
    would only fail later and far from the cause.
    """
    if isinstance(value, Secret):
        return value.value
    if not isinstance(value, str) or not _PLACEHOLDER.fullmatch(value) or not _robot_is_running():
        return value
    if value.startswith("%"):
        found = os.environ.get(value[1:])
    else:
        found = BuiltIn().get_variable_value(value, None)
    if found is None:
        raise ValueError(
            f"Could not resolve {value}: no such variable. Check the name and its scope."
        )
    return reveal(found)


def _robot_is_running() -> bool:
    return EXECUTION_CONTEXTS.current is not None
