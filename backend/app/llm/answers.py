"""Fields of the forms that the AI fills in. Models leave some empty, or write them another way."""

import json
import re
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


_SHORT_NAMES = re.compile(r"\s*[ES]\d+(\s*[,;]\s*[ES]\d+)+\s*")


def _as_texts(value: object) -> object:
    """Also "S1, S2" are two. But "S1 - S2" is one, a formula."""
    if isinstance(value, str) and _SHORT_NAMES.fullmatch(value):
        return re.findall(r"[ES]\d+", value)
    return as_list(value)


Texts = Annotated[list[Text], BeforeValidator(_as_texts)]
