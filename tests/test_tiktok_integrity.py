"""TikTok consent is bound to actual media bytes and probed duration."""
import hashlib
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ["PEAKCUT_DATA"] = tempfile.mkdtemp(prefix="pc-tt-integrity-")
os.environ["DATABASE_URL"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import accounts, auth, ctx, db, jobs, posting, tiktok_compliance

db.init()
failures = []
def check(name, good):
    print(("PASS " if good else "FAIL ") + name)
    if not good:
        failures.append(name)

INFO = {"creator_username":"qa","creator_nickname":"QA",
        "privacy_level_options":["SELF_ONLY"],"comment_disabled":True,
        "duet_disabled":True,"stitch_disabled":True,
        "max_video_post_duration_sec":60}
REVIEW = {"account_id":"acc_tt","privacy_level":"SELF_ONLY","caption":"Original synthetic clip",
          "allow_comment":False,"allow_duet":False,"allow_stitch":False,
          "commercial_content":False,"brand_organic":False,"branded_content":False,
          "music_confirmed":True,"rights_confirmed":True,"consent":True}
accounts._tiktok_creator = lambda acc: INFO
source = Path(tempfile.mkdtemp(prefix="pc-tt-source-"))/"synthetic.mp4"
subprocess.run(["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y",
                "-f","lavfi","-i","testsrc2=size=240x426:rate=30",
                "-t","5","-an","-c:v","libx264","-pix_fmt","yuv420p",str(source)],
               check=True,timeout=60)
want_hash = hashlib.sha256(source.read_bytes()).hexdigest()
try:
    actual_hash, actual_duration = tiktok_compliance.media_fingerprint(source)
    check("fingerprint hashes real synthetic MP4 bytes", actual_hash == want_hash)
    check("duration is probed from silent video", 4.9 <= actual_duration <= 5.1)
except AttributeError:
    check("real media fingerprint function exists", False)

u,_ = auth._create("integrity@example.com","Integrity",password_hash="x")
with ctx.as_user(u.id):
    accounts._put({"id":"acc_tt","name":"@qa","platform":"tiktok","open_id":"qa","added":time.time()})
    j = jobs.create({"type":"file","path":"","name":"synthetic"}, {}, enqueue=False)
    d = Path(j["dir"])/"clips"; d.mkdir(exist_ok=True)
    target = d/"clip.mp4"; target.write_bytes(source.read_bytes())
    clip = {"id":"clip1","status":"done","file":"clip.mp4","cover":"","title":"Synthetic",
            "description":"","hashtags":[],"score":90,"start":0,"end":5}
    j["clips"].append(clip); j["status"]="done"; jobs.save(j)
    queued = posting.enqueue(j,clip,["acc_tt"],tiktok_review=REVIEW)
    p = queued[0]
    snap = p["tiktok_review"]
    check("review binds SHA-256 to exact bytes", snap.get("media_sha256") == want_hash)
    check("review binds actual duration", abs(snap.get("media_duration_sec",0)-5.0) < 0.2)

    # Same path and unchanged clip metadata, different bytes: must never reach TikTok.
    with target.open("ab") as f:
        f.write(b"unexpected altered bytes")
    calls=[]
    accounts.tiktok_upload=lambda *args,**kwargs: (calls.append(True) or ("id",""))
    posting._post(p)
    check("same-name modified MP4 rejected before upload", p["status"]=="failed" and not calls)

    clip2 = {**clip, "id":"clip2", "end":10, "file":"other.mp4"}
    (d/"other.mp4").write_bytes(source.read_bytes())
    try:
        posting.enqueue(j,clip2,["acc_tt"],tiktok_review=REVIEW)
    except ValueError:
        check("claimed duration cannot contradict real MP4", True)
    else:
        check("claimed duration cannot contradict real MP4", False)

    # The uploader must consume a frozen verified copy, even if the source mutates after validation.
    stable = d/"stable.mp4"; stable.write_bytes(source.read_bytes())
    stable_clip = {**clip, "id":"stable", "file":"stable.mp4"}
    j["clips"].append(stable_clip); jobs.save(j)
    stable_post = posting.enqueue(j,stable_clip,["acc_tt"],tiktok_review=REVIEW)[0]
    snapshot_bytes = source.read_bytes()
    sent_bytes = []
    def upload_race(acc, upload_path, caption, review, **kwargs):
        with stable.open("ab") as f:
            f.write(b"changed during upload initialization")
        sent_bytes.append(upload_path.read_bytes())
        return "synthetic-remote-id", ""
    accounts.tiktok_upload = upload_race
    posting._post(stable_post)
    check("upload reads isolated snapshot despite source mutation",
          stable_post["status"] == "posted" and sent_bytes == [snapshot_bytes])

    clip3 = {**clip, "id":"clip3", "file":"bad.mp4"}
    (d/"bad.mp4").write_bytes(b"not a real mp4")
    try:
        posting.enqueue(j,clip3,["acc_tt"],tiktok_review=REVIEW)
    except (ValueError, RuntimeError):
        check("invalid media fails closed", True)
    else:
        check("invalid media fails closed", False)

print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
sys.exit(bool(failures))
