"""Opt-in real pt-BR ASR -> automatic selection -> 9:16 export QA. Never touches the running server."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

parser = argparse.ArgumentParser(description="PEAKCUT-03 Portuguese physical QA; all writes on D:")
parser.add_argument("--input", required=True, help="Finished gameplay MP4 copied into the QA directory")
parser.add_argument("--qa-dir", default=r"D:\PeakCutQA\peakcut03")
parser.add_argument("--ai-config-readonly", help="Read the existing PeakCut ai.json in place; never copy it")
args = parser.parse_args()
qa = Path(args.qa_dir).resolve()
src = Path(args.input).resolve()
if os.name == "nt" and qa.drive.upper() != "D:":
    parser.error("QA directory must be on D: to protect the small production C: volume")
try:
    src.relative_to(qa)
except ValueError:
    parser.error("Source must be a finished COPY inside the QA directory")
if not src.is_file():
    parser.error("Source video not found")
model_name = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
model_dir = qa / "models" / model_name
os.environ.update(
    PEAKCUT_DATA=str(qa / "isolated_data"),
    PEAKCUT_MODELS=str(qa / "models"),
    PEAKCUT_ASR_PT_DIR=str(model_dir),
    PEAKCUT_ASR_PROVIDER="cpu",
    PEAKCUT_ASR_THREADS="4",
    PEAKCUT_ASR_COPIES="1",
    PEAKCUT_ASR_URL="",
    PEAKCUT_AI_KEY="",
    PEAKCUT_AI_KEY_FILE="",
    DATABASE_URL="",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from studio import ai, brain, config, fetch_model, media, render, transcribe  # noqa: E402

if args.ai_config_readonly:
    ai_config = Path(args.ai_config_readonly).resolve()
    if ai_config.name != "ai.json" or not ai_config.is_file():
        parser.error("Only an existing ai.json can be used read-only")
    ai._file = lambda: ai_config  # reuse existing app configuration without copying or printing its key
    if not ai.ready():
        raise RuntimeError("Existing Gemini configuration is not ready")

if not fetch_model.ready("pt"):
    print("SKIP/BLOCKED: verified pt model not installed in QA; no download triggered")
    sys.exit(2)

work = qa / "results" / src.stem
work.mkdir(parents=True, exist_ok=True)
config.FONTS_DIR.mkdir(parents=True, exist_ok=True)
for font in (config.ROOT / "studio" / "fonts").glob("*.ttf"):
    target = config.FONTS_DIR / font.name
    if not target.exists():
        shutil.copy2(font, target)

info = media.probe(src)
wav = work / "speech.wav"
media.extract_audio(src, wav)
audio = media.load_audio(wav)
asr_started = time.perf_counter()
words = transcribe.transcribe(audio, lang="pt")
elapsed = round(time.perf_counter() - asr_started, 2)
duration = min(info["duration"], len(audio) / 16000)
if len(words) < 8:
    raise AssertionError(f"Insufficient intelligible speech: {len(words)} tokens, needs at least 8")
if not all(w["w"].strip() and 0 <= w["s"] <= w["e"] <= duration + 0.05 for w in words):
    raise AssertionError("Timestamp ordering / duration invalid")
if not all(a["s"] <= b["s"] for a, b in zip(words, words[1:])):
    raise AssertionError("Words arrived out of chronological order")

db = media.loudness_per_second(audio)
clips, decision = brain.find_clips(words, db, duration,
                                  title="GTA gameplay em português", uploader="Criador Exemplo",
                                  max_clips=1, min_len=10, max_len=min(30, int(duration)),
                                  force=True, log=lambda m: print("Selector:", m))
if not clips:
    raise AssertionError("Automatic selection returned zero candidate clips")
chosen = clips[0]
if args.ai_config_readonly and (not decision.get("model") or
                                chosen.get("reason", "").lower().startswith("picked by loudness")):
    raise AssertionError("Gemini did not select a semantic clip: QA cannot certify AI selection")
if not (0 <= chosen["start"] < chosen["end"] <= duration + 0.05):
    raise AssertionError("Automatic cut outside source duration")
chosen.setdefault("hook", "Olha essa jogada!")
chosen.setdefault("title", "Momento da live")
output_name = "pt_ai_cut" if args.ai_config_readonly else "pt_auto_cut"
result = render.render_clip(src, work, output_name, chosen, words, info["width"], info["height"])
outfile = work / result["file"]
probe = subprocess.run(
    ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(outfile)],
    check=True, capture_output=True, text=True, encoding="utf-8")
details = json.loads(probe.stdout)
tracks = {s["codec_type"]: s for s in details["streams"]}
if not outfile.is_file() or outfile.stat().st_size < 50000 or not {"video", "audio"} <= tracks.keys():
    raise AssertionError("Cut was not exported with both video and audio")
v = tracks["video"]
if int(v["height"]) <= int(v["width"]):
    raise AssertionError("Export is not vertical 9:16")
ass = work / f"{output_name}.ass"
if not ass.exists() or "Dialogue:" not in ass.read_text(encoding="utf-8-sig"):
    raise AssertionError("Portuguese caption/subtitle file missing")
report = {
    "status": "PASS_AI" if args.ai_config_readonly else "PASS_FALLBACK_ONLY",
    "model": model_name, "source_copy": src.name,
    "source_sec": round(duration, 2), "word_count": len(words),
    "pt_excerpt": " ".join(w["w"] for w in words[:25]),
    "asr_elapsed_sec": elapsed, "realtime_ratio": round(elapsed / max(duration, 1), 2),
    "selector": decision, "clip_start": chosen["start"], "clip_end": chosen["end"],
    "export": str(outfile), "width": int(v["width"]), "height": int(v["height"]),
    "audio_codec": tracks["audio"].get("codec_name"), "published": False,
}
(work / "qa_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print("PASS", json.dumps(report, ensure_ascii=False))
