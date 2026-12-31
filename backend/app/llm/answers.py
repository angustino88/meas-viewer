"""Fields of the forms that the AI fills in. Models leave some empty, or write them another way."""

import json
from typing import Annotated

from pydantic import BeforeValidator

Text = Annotated[str, BeforeValidator(lambda x: "" if x is None else str(x))]


def as_list(value: object) -> object:
    """A model can leave it empty, write the only one without a list, or the list as a text."""
    if isinstance(value, str) and value.lstrip().startswith("["):
        try:
            return json.loads(value)
        except ValueError:
            return [value]
    if value is None or value == "":
        return []
    return [value] if isinstance(value, str | dict) else value
