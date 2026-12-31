"""Install only the two model files from the pinned Xenova multilingual-e5-small export."""

import hashlib
import shutil
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

URL = "https://registry.npmjs.org/researchbook-e5-multi/-/researchbook-e5-multi-1.0.0.tgz"
FILES = {
    "model_quantized.onnx": "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
}


def install():
    folder = Path(__file__).resolve().parent / "e5"
    folder.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=folder) as tmp:
        with (
            urlopen(URL, timeout=120) as response,
            tarfile.open(fileobj=response, mode="r|gz") as archive,
        ):
            for item in archive:
                name = item.name.removeprefix("package/")
                if name in FILES and item.isfile():
                    with (Path(tmp) / name).open("wb") as out:
                        shutil.copyfileobj(archive.extractfile(item), out)
        for name, expected in FILES.items():
            with (Path(tmp) / name).open("rb") as data:
                if hashlib.file_digest(data, "sha256").hexdigest() != expected:
                    raise ValueError(f"Incorrect checksum for {name}")
        for name in FILES:
            (Path(tmp) / name).chmod(0o644)
            (Path(tmp) / name).replace(folder / name)


if __name__ == "__main__":
    install()
