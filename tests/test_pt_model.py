"""PEAKCUT-03: pt speech model integrity and D: staging using disposable audio-model fixtures."""
import hashlib
import io
import os
import sys
import tarfile
import tempfile
from pathlib import Path

temp = Path(tempfile.mkdtemp(prefix="pc-ptmodel-"))
os.environ.update(
    PEAKCUT_DATA=str(temp / "data"),
    PEAKCUT_MODELS=str(temp / "data" / "models"),
    PEAKCUT_ASR_PT_DIR="",
    DATABASE_URL="",
    PEAKCUT_AI_KEY="",
    PEAKCUT_AI_KEY_FILE="",
)

sys.path.insert(0, ".")
from studio import config, fetch_model  # noqa: E402

MODEL = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
OFFICIAL_SHA = "1495e91b59d7fc53ddca91f3431758ec99f8fa253fdb0e1e851be0f72b14b0f9"
OFFICIAL_SIZE = 487211443

assert fetch_model.known("pt"), "Missing Portuguese speech model"
assert fetch_model.MODELS["pt"][1] == MODEL
assert fetch_model.MODELS["pt"][5] == OFFICIAL_SHA
assert fetch_model.MODELS["pt"][3] >= 600
assert hasattr(config, "ASR_MODEL_PT_DIR")

english_before = fetch_model.folder("en")
assert fetch_model.folder("pt") == config.MODELS_DIR / MODEL

folder = temp / "different-drive" / MODEL
config.ASR_MODEL_PT_DIR = folder
assert fetch_model.folder("pt") == folder
assert fetch_model.folder("en") == english_before

fixture = temp / "fixture" / MODEL
fixture.mkdir(parents=True)
for name in ("tokens.txt", "encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx"):
    (fixture / name).write_bytes(b"test-only")
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w:bz2") as archive:
    archive.add(fixture, arcname=MODEL)
raw = buf.getvalue()
correct_sha = hashlib.sha256(raw).hexdigest()
original_model = fetch_model.MODELS["pt"]
fetch_model.MODELS["pt"] = original_model[:5] + (correct_sha,)
record = []
corrupt = [True]

def fake_save(lang, dest):
    assert lang == "pt"
    record.append(Path(dest))
    Path(dest).write_bytes(raw)
    return "0" * 64 if corrupt[0] else correct_sha

fetch_model._save = fake_save
try:
    fetch_model.ensure("pt")
    raise AssertionError("Corrupted Portuguese model was accepted")
except RuntimeError as err:
    assert "fingerprint" in str(err) or "SHA-256" in str(err)
assert not fetch_model.ready("pt")
assert not folder.exists()
corrupt[0] = False
fetch_model.ensure("pt")
assert fetch_model.ready("pt")
assert record and all(p.parent == folder.parent for p in record), record
assert not list(config.MODELS_DIR.glob("speech-model-pt*"))
assert sorted(p.name for p in folder.iterdir()) == [
    "decoder.int8.onnx", "encoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"
]
assert not fetch_model.ready("en")

# A mistaken directory override must not target arbitrary personal files.
config.ASR_MODEL_PT_DIR = temp / "personal-videos"
try:
    fetch_model.folder("pt")
    raise AssertionError("A non-model folder override was accepted")
except ValueError:
    pass

# Even a correctly named pre-existing directory is never destroyed to make room for a model.
occupied = temp / "existing" / MODEL
occupied.mkdir(parents=True)
(occupied / "user-note.txt").write_text("preserve", encoding="utf-8")
config.ASR_MODEL_PT_DIR = occupied
try:
    fetch_model.ensure("pt")
    raise AssertionError("A pre-existing folder was overwritten")
except RuntimeError:
    pass
assert (occupied / "user-note.txt").read_text(encoding="utf-8") == "preserve"
assert not fetch_model.ready("pt")
print("PASS pt catalogue, pinned SHA, D staging, integrity, existing files and English untouched")
