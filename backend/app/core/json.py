from pydantic_core import to_json


def dump(content) -> bytes:
    """JSON, also of NumPy arrays and numbers. NaN and infinity, which JSON does not know, are null.

    Not with orjson: it writes past the end of its memory (CVE-2026-111186, CVE-2026-120506).
    """
    return to_json(content, inf_nan_mode="null", fallback=lambda x: x.tolist())
