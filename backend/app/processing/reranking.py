"""Reads a question together with each passage, on CPU, and says how well they fit. Never fetch
files here, and send texts to nobody but the own service with the models, see model_service.py.

The vectors of E5 are made of one text alone, so they only know what it is about. This model
(cross-encoder/mmarco-mMiniLMv2-L12-H384-v1, 14 languages) compares the words of both, which takes
a hundred times as long. So it only gets the few best passages of the search. Without its files,
everything works as before."""

import json
import logging
import threading
import time
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.core.config import get_settings
from app.processing import model_client

MODEL = Path(__file__).resolve().parents[2] / "reranker"
VERSION = "mmarco-mMiniLMv2-L12-H384-v1"
LONGEST = 256  # tokens of a question with its passage
AT_ONCE = 8
WAIT = 5  # seconds for others. Then the order stays as it is
_lock = threading.Lock()
took = 0.6  # seconds for one question without the waiting, about as the last ones
missed = 0  # how often it was there and could not answer. Such a result is not kept, see hub.search
log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _load():
    if not (MODEL / "model.onnx").exists():
        return None
    import onnxruntime as ort
    from tokenizers import Tokenizer

    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
    tokenizer.enable_truncation(LONGEST, strategy="longest_first")
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
    session = ort.InferenceSession(
        str(MODEL / "model.onnx"), options, providers=["CPUExecutionProvider"]
    )
    return tokenizer, session


def there() -> bool:
    """Also with the service: it has the same files, because it is the same image"""
    return (MODEL / "model.onnx").exists()


def scores(pairs: Sequence[tuple[str, str]]) -> list[float] | None:
    """For each pair of a question and a text: about 8 if the text answers it, about -8 if it is
    about something else. None: there is no model, or it is busy for too long."""
    global missed, took
    if not pairs or not there():
        return None
    if get_settings().models_url:
        data = model_client.ask("/rank", {"pairs": list(pairs)})
        missed += data is None
        return None if data is None else json.loads(data)
    if not _lock.acquire(timeout=WAIT):
        missed += 1
        return None
    try:
        if not (model := _load()):
            return None
        tokenizer, session = model
        begin = time.monotonic()
        found = np.zeros(len(pairs), dtype=np.float32)
        # Texts of the same length together: a short one has to wait for the longest
        order = sorted(range(len(pairs)), key=lambda i: len(pairs[i][0]) + len(pairs[i][1]))
        for at in range(0, len(order), AT_ONCE):
            some = order[at : at + AT_ONCE]
            batch = tokenizer.encode_batch([pairs[i] for i in some])
            ids = np.asarray([b.ids for b in batch], dtype=np.int64)
            mask = np.asarray([b.attention_mask for b in batch], dtype=np.int64)
            inputs = dict(input_ids=ids, attention_mask=mask, token_type_ids=np.zeros_like(ids))
            out = session.run(None, {i.name: inputs[i.name] for i in session.get_inputs()})[0]
            found[some] = out.reshape(len(some), -1)[:, 0]
        if not np.isfinite(found).all():
            raise ValueError("Invalid output of the reranker")
        took += (time.monotonic() - begin - took) / 5
        return found.tolist()
    except Exception:
        log.exception("The passages could not be read again, so their order stays")
        missed += 1
        return None
    finally:
        _lock.release()
