"""CPU inference with pinned BGE and cross-encoder ONNX exports."""

from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Any

import numpy as np
from tokenizers import Tokenizer  # type: ignore[import-untyped]

from apps.api.database import settings

# Both encoders ship byte-identical BERT tokenizer files.
_load = Lock()


def tokenizer(name: str = "bge") -> Tokenizer:
    # Always key by the resolved name. tokenizer() and tokenizer("bge") otherwise
    # evict the much larger generation tokenizer on every request.
    with _load:
        return _tokenizer(name)


@lru_cache(maxsize=2)
def _tokenizer(name: str) -> Tokenizer:
    path = settings.model_dir / f"{name}.json"
    if not path.is_file():
        raise FileNotFoundError("Run scripts/models.py")
    tok = Tokenizer.from_file(str(path))
    tok.no_truncation()
    tok.no_padding()
    return tok


def count(text: str, name: str = "bge") -> int:
    return len(tokenizer(name).encode(text, add_special_tokens=False).ids)


@lru_cache(maxsize=2)
def _session(path: Path) -> Any:
    import onnxruntime as ort  # type: ignore[import-untyped]

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = settings.inference_threads
    opts.inter_op_num_threads = 1
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])


def predict(name: str, passages: list[str], query: str | None = None) -> list[list[float]]:
    with _load:
        session = _session(settings.model_dir / f"{name}.onnx")
    output: list[list[float]] = []
    for offset in range(0, len(passages), 8):
        entries = [
            tokenizer().encode(query, t) if query is not None else tokenizer().encode(t)
            for t in passages[offset : offset + 8]
        ]
        length = max(len(e.ids) for e in entries)
        if length > 512:
            raise ValueError("model_input_too_long")
        for e in entries:
            e.pad(length)
        feed = {
            key: np.array([getattr(entry, attribute) for entry in entries], dtype=np.int64)
            for key, attribute in (
                ("input_ids", "ids"),
                ("attention_mask", "attention_mask"),
                ("token_type_ids", "type_ids"),
            )
        }
        scores = session.run(None, feed)[0]
        if name == "bge":
            scores = scores[:, 0, :]
            scores /= np.maximum(1e-12, np.linalg.norm(scores, axis=1, keepdims=True))
        output.extend(scores.tolist())
    return output


def embed(passages: list[str]) -> list[list[float]]:
    return predict("bge", passages)


def rerank(query: str, passages: list[str]) -> list[float]:
    # Split long pairs into overlapping windows rather than truncating either side.
    budget = 509 - count(query)
    if budget < 32:
        raise ValueError("question_too_long")
    windows = []
    owners = []
    for i, passage in enumerate(passages):
        offsets = tokenizer().encode(passage, add_special_tokens=False).offsets
        for start in range(0, len(offsets), budget - min(32, budget // 4)):
            end = min(start + budget, len(offsets))
            windows.append(passage[offsets[start][0] : offsets[end - 1][1]])
            owners.append(i)
            if end == len(offsets):
                break
    result = [-100.0] * len(passages)
    for owner, score in zip(owners, predict("rerank", windows, query), strict=True):
        result[owner] = max(result[owner], score[0])
    return result
