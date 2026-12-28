"""Fetch pinned, data-only model files. Nothing from a model repository is executed."""

import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx

BGE = "BAAI/bge-small-en-v1.5/resolve/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
RANK = "cross-encoder/ms-marco-MiniLM-L6-v2/resolve/233902d25c440f23af6f7d6e94d2946bac0bee0a"
QWEN = "Qwen/Qwen2.5-3B-Instruct/resolve/aa8e72537993ba99e69dfaafa59ed015b17504d1"
FILES = {
    "bge.json": (
        BGE + "/tokenizer.json",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    ),
    "qwen.json": (
        QWEN + "/tokenizer.json",
        "c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539",
    ),
    "bge.onnx": (
        BGE + "/onnx/model.onnx",
        "828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35",
    ),
    "rerank.onnx": (
        RANK + "/onnx/model.onnx",
        "5d3e70fd0c9ff14b9b5169a51e957b7a9c74897afd0a35ce4bd318150c1d4d4a",
    ),
}


def verify(path: Path, checksum: str) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() == checksum


def install(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for name, (remote, checksum) in FILES.items():
        path = root / name
        if not verify(path, checksum):
            with NamedTemporaryFile(dir=root, delete=False) as tmp:
                temp = Path(tmp.name)
                try:
                    with httpx.stream(
                        "GET", "https://huggingface.co/" + remote, timeout=90, follow_redirects=True
                    ) as response:
                        response.raise_for_status()
                        for part in response.iter_bytes():
                            tmp.write(part)
                    tmp.close()
                    if not verify(temp, checksum):
                        raise RuntimeError("Model checksum mismatch: " + name)
                    temp.replace(path)
                finally:
                    tmp.close()
                    temp.unlink(missing_ok=True)
        print("Verified", name)


if __name__ == "__main__":
    install(Path(os.getenv("MODEL_DIR", "data/models")))
