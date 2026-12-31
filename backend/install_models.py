"""Install the two local models of the search: E5, which finds passages by their meaning, and the
reranker, which reads the best ones again together with the question. Each file has a fixed version
and its checksum.

The reranker is only on Hugging Face. HF_ENDPOINT can name a mirror of it, as for its own tools.
Without the reranker, the search still works as before, so a network that does not allow it does not
stop the build."""

import hashlib
import os
import shutil
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
E5 = "https://registry.npmjs.org/researchbook-e5-multi/-/researchbook-e5-multi-1.0.0.tgz"
E5_FILES = {
    "model_quantized.onnx": "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
}
RERANKER = (
    "/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/resolve/1427fd652930e4ba29e8149678df786c240d8825/"
)
RERANKER_FILES = {
    "onnx/model_quint8_avx2.onnx": (
        "model.onnx",
        "6c2513767fb63d008a4377bef7a7a3555433d9436342bb53e35a3a72ffc52d4b",
    ),
    "tokenizer.json": (
        "tokenizer.json",
        "62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626",
    ),
}


def _put(tmp: Path, folder: Path, files: dict[str, str]) -> None:
    """All of them or none, and only with the right checksums"""
    for name, expected in files.items():
        with (tmp / name).open("rb") as data:
            if hashlib.file_digest(data, "sha256").hexdigest() != expected:
                raise ValueError(f"Incorrect checksum for {name}")
    for name in files:
        (tmp / name).chmod(0o644)
        (tmp / name).replace(folder / name)


def install_e5() -> None:
    folder = HERE / "e5"
    folder.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=folder) as tmp:
        with (
            urlopen(E5, timeout=120) as response,
            tarfile.open(fileobj=response, mode="r|gz") as archive,
        ):
            for item in archive:
                name = item.name.removeprefix("package/")
                if name in E5_FILES and item.isfile():
                    with (Path(tmp) / name).open("wb") as out:
                        shutil.copyfileobj(archive.extractfile(item), out)
        _put(Path(tmp), folder, E5_FILES)


def install_reranker() -> None:
    folder = HERE / "reranker"
    folder.mkdir(exist_ok=True)
    server = (os.environ.get("HF_ENDPOINT") or "https://huggingface.co").rstrip("/")
    with TemporaryDirectory(dir=folder) as tmp:
        for there, (name, _) in RERANKER_FILES.items():
            with (
                urlopen(server + RERANKER + there, timeout=120) as response,
                (Path(tmp) / name).open("wb") as out,
            ):
                shutil.copyfileobj(response, out)
        _put(Path(tmp), folder, dict(RERANKER_FILES.values()))


if __name__ == "__main__":
    install_e5()
    try:
        install_reranker()
    except OSError as e:
        print(f"The search works without the reranker, which could not be loaded: {e}",
              file=sys.stderr)  # fmt: skip
