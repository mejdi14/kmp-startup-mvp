"""Fetch the two public speech models once, during image construction."""
import hashlib
from pathlib import Path
import shutil
import urllib.request

models = {
    "base": ("ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66",
             "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"),
    "base.en": ("3d3d5dee26484f91867d81cb899cfcf72b96be6c",
                "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef"),
}
for name, (revision, expected) in models.items():
    directory = Path("/models") / name
    directory.mkdir(parents=True)
    for filename in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"):
        source = f"https://huggingface.co/Systran/faster-whisper-{name}/resolve/{revision}/{filename}"
        with urllib.request.urlopen(source, timeout=120) as response:
            with (directory / filename).open("wb") as target:
                shutil.copyfileobj(response, target)
    with (directory / "model.bin").open("rb") as weights:
        if hashlib.file_digest(weights, "sha256").hexdigest() != expected:
            raise ValueError("Unexpected speech model digest")
