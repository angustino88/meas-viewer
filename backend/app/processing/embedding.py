"""Multilingual E5, on CPU. Never fetch files here, and send texts to nobody but the own service
with the models, see model_service.py."""

import logging
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.core.config import get_settings
from app.processing import model_service

MODEL = Path(__file__).resolve().parents[2] / "e5"
_lock = threading.Lock()
MOST_ASKED = 200
_asked: dict[str, np.ndarray] = {}  # only in memory
log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _load():
    if not (MODEL / "model_quantized.onnx").exists():
        return None
    import onnxruntime as ort
    from tokenizers import Tokenizer

    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
    session = ort.InferenceSession(
        str(MODEL / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"]
    )
    return tokenizer, session


def of_question(text: str) -> np.ndarray | None:
    """The same question is asked for the workspace and for what other teams have published. Without
    the second time, it does not wait again behind the passages of the background job."""
    if (found := _asked.get(text)) is None:
        if (made := encode([text], query=True)) is None:
            return None
        if len(_asked) >= MOST_ASKED:
            _asked.clear()
        found = _asked[text] = made[0]
    return found


def encode(texts: list[str], *, query: bool = False) -> np.ndarray | None:
    """Use the E5 prefixes and average the tokens other than padding."""
    if get_settings().models_url:
        patience = model_service.SOON if query else model_service.LONGEST
        data = model_service.ask("/embed", {"texts": texts, "query": query}, patience)
        return None if data is None else np.frombuffer(data, "<f4").reshape(len(texts), -1)
    try:
        with _lock:
            model = _load()
            if not model:
                return None
            tokenizer, session = model
            prefix = "query: " if query else "passage: "
            batch = tokenizer.encode_batch([prefix + t for t in texts])
            ids = np.asarray([b.ids for b in batch], dtype=np.int64)
            mask = np.asarray([b.attention_mask for b in batch], dtype=np.int64)
            inputs = dict(input_ids=ids, attention_mask=mask, token_type_ids=np.zeros_like(ids))
            hidden = session.run(None, {i.name: inputs[i.name] for i in session.get_inputs()})[0]
            pooled = (hidden * mask[:, :, None].astype(np.float32)).sum(axis=1)
            vectors = pooled / np.linalg.norm(pooled, axis=1, keepdims=True)
            if vectors.shape != (len(texts), 384) or not np.isfinite(vectors).all():
                raise ValueError("Invalid E5 output")
            return vectors
    except Exception:
        log.exception("Local embedding failed, using word search")
        return None
