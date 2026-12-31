"""Adapt the pinned desktop source in the image only. Never import it at build time."""
from pathlib import Path
import hashlib

path = Path("app.py")
if hashlib.sha256(path.read_bytes()).hexdigest() != "49ea0eb486eb2c6ed45bdc3e6854a8b4f144a5900a1f3593598948b12eb27c7a":
    raise ValueError("Review the engine adapter before changing the desktop revision.")

source = path.read_text()
changes = (
    ("DATA = ROOT / 'data'", "DATA = Path(os.environ['SHADOW_LIBRARY'])"),
    ("WhisperModel('base.en' if language=='en' else 'base', device='cpu', compute_type='int8', download_root=str(MODEL_CACHE))",
     "WhisperModel('/models/base.en' if language=='en' else '/models/base', device='cpu', compute_type='int8', cpu_threads=2, local_files_only=True)"),
    ("Loading the speech model… First use may download about 150 MB.", "Loading the speech model…"),
    ("First use for each language needs an internet connection to download about 150 MB. Check your connection, free disk space and access to this folder, then retry. Existing lessons are kept.",
     "Please try again later. Existing lessons are kept."),
    ("Transcribing speech on your Mac…", "Transcribing speech…"),
    ("Converting your file on your Mac…", "Converting your file…"),
    ("Check your connection for the first model download, then try again.", "Please try again later."),
    # Prevent an oversized history or a long series of edits from making a lesson unreadable.
    ("temp.replace(target)", "if temp.stat().st_size > LESSON_JSON_LIMIT: raise OSError('Session full')\n            temp.replace(target)"),
)
for original, replacement in changes:
    if source.count(original) != 1:
        raise ValueError(f"Unexpected desktop source near {original}")
    source = source.replace(original, replacement)
path.write_text(source)
