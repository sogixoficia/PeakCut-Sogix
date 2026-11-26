"""TikTok Direct Post must never duplicate an upload after timeout/crash."""
import os
import json
import sys
import tempfile
import time
from pathlib import Path

os.environ["PEAKCUT_DATA"] = tempfile.mkdtemp(prefix="pc-tt-idem-")
os.environ["DATABASE_URL"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import accounts, auth, ctx, db, jobs, posting, tiktok_compliance
# Idempotency test uses synthetic bytes; real media hashing is exercised separately.
tiktok_compliance.media_fingerprint = lambda path: ("f" * 64, 5.0)

db.init()
fails = []
def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)

INFO = {"creator_username":"qa", "creator_nickname":"QA",
        "privacy_level_options":["SELF_ONLY"], "comment_disabled":True,
        "duet_disabled":True, "stitch_disabled":True,
        "max_video_post_duration_sec":60}
REVIEW = {"account_id":"acc_tt","privacy_level":"SELF_ONLY","caption":"QA original #clip",
          "allow_comment":False,"allow_duet":False,"allow_stitch":False,
          "commercial_content":False,"brand_organic":False,"branded_content":False,
          "music_confirmed":True,"rights_confirmed":True,"consent":True,
          "duration_sec":5}
accounts._tiktok_creator = lambda acc: INFO
events = []

def fake_post(acc, endpoint, body, label):
    if endpoint.endswith("/video/init/"):
        events.append("init")
        return {"publish_id":"pub-001","upload_url":"https://example.invalid/upload"}
    if endpoint.endswith("/status/fetch/"):
        events.append("status")
        return {"status":"PUBLISH_COMPLETE","publicly_available_post_id":[]}
    raise AssertionError(endpoint)

class Uploaded:
    status_code=200
    text=""
def fake_put(url, content, timeout, headers):
    events.append("upload")
    return Uploaded()

accounts._tt_post, accounts.httpx.put = fake_post, fake_put
media = Path(tempfile.mkdtemp(prefix="pc-tt-vid-")) / "qa.mp4"
media.write_bytes(b"synthetic qa video bytes")

try:
    result = accounts.tiktok_upload({"id":"acc_tt"},media,REVIEW["caption"],REVIEW,
                                    on_init=lambda pid: events.append("saved:"+pid))
    check("publish id persisted before media bytes sent", events[:3] == ["init","saved:pub-001","upload"])
    check("fresh upload reaches complete status", result[0] == "pub-001")
except TypeError:
    check("publish id callback supported", False)

events.clear()
try:
    result = accounts.tiktok_upload({"id":"acc_tt"},media,REVIEW["caption"],REVIEW,publish_id="pub-001")
    check("reconciliation never creates new init or upload", events == ["status"] and result[0] == "pub-001")
except TypeError:
    check("publish id reconciliation supported", False)

u,_ = auth._create("idempotent@example.com","Idempotent",password_hash="x")
with ctx.as_user(u.id):
    accounts._put({"id":"acc_tt","name":"@qa","platform":"tiktok","open_id":"qa","added":time.time()})
    j = jobs.create({"type":"file","path":"","name":"qa"}, {}, enqueue=False)
    d = Path(j["dir"])/"clips"; d.mkdir(exist_ok=True)
    (d/"qa.mp4").write_bytes(b"synthetic qa video bytes")
    clip = {"id":"clip1","status":"done","file":"qa.mp4","cover":"","title":"QA",
            "description":"","hashtags":[],"score":90,"start":0,"end":5}
    j["clips"].append(clip); j["status"]="done"; jobs.save(j)
    p = posting.enqueue(j,clip,["acc_tt"],tiktok_review=REVIEW)[0]
    seen=[]
    def ambiguous(*args,**kwargs):
        seen.append(kwargs)
        if callable(kwargs.get("on_init")): kwargs["on_init"]("pub-002")
        raise TimeoutError("network timeout after TikTok init")
    accounts.tiktok_upload = ambiguous
    posting._post(p)
    check("ambiguous upload persists publish id", p.get("tiktok_publish_id") == "pub-002")
    check("ambiguous upload does not schedule a second init", p["status"] == "failed")
    try:
        posting.enqueue(j,clip,["acc_tt"],tiktok_review=REVIEW)
    except ValueError:
        check("fresh enqueue cannot bypass failed post with publish id", True)
    else:
        check("fresh enqueue cannot bypass failed post with publish id", False)
    accounts._put({"id":"acc_ig","name":"@ig","platform":"instagram","added":time.time()})
    before_queue=len(posting._posts)
    try:
        posting.enqueue(j,clip,["acc_ig","acc_tt"],tiktok_review=REVIEW)
    except ValueError:
        pass
    check("TikTok fence rejects multi-platform enqueue atomically", len(posting._posts)==before_queue)
    posting._posts[:] = json.loads(posting._FILE.read_text(encoding="utf-8"))
    p = next(x for x in posting._posts if x["id"] == p["id"])
    try:
        posting.enqueue(j,clip,["acc_tt"],tiktok_review=REVIEW)
    except ValueError:
        check("restart persists duplicate-init enqueue fence", True)
    else:
        check("restart persists duplicate-init enqueue fence", False)
    p.update(status="scheduled",tries=0)
    accounts.tiktok_upload = lambda *args,**kwargs: (seen.append(kwargs) or ("pub-002",""))
    posting._post(p)
    check("retry reconciles existing publish id", seen[-1].get("publish_id") == "pub-002")
    lost_job = jobs.get(j["id"])
    lost_job["clips"] = []
    jobs.save(lost_job)
    p.update(status="scheduled",tiktok_publish_id="pub-002")
    before=len(seen)
    posting._post(p)
    check("status-only reconciliation works without local clip",
          p["status"] == "posted" and len(seen)==before+1 and seen[-1].get("publish_id")=="pub-002")

with ctx.as_user(u.id):
    p.update(status="posting", tiktok_publish_id="pub-002")
    lost_job = jobs.get(j["id"])
    another = {**clip, "id":"orphan-clip", "file":"orphan.mp4"}
    lost_job["clips"].append(another); jobs.save(lost_job)
    orphan = {**p, "id":"orphan-no-pid", "clip":"orphan-clip", "status":"posting",
              "tiktok_publish_id":None, "tiktok_init_inflight":True}
    posting._posts.append(orphan)
    try:
        posting.recover_incomplete_tiktok_posts()
        check("restart requeues known publish id for status reconciliation", p["status"] == "scheduled")
        check("restart blocks unknown init instead of creating duplicate", orphan["status"] == "failed")
        try:
            posting.enqueue(lost_job,another,["acc_tt"],tiktok_review=REVIEW)
        except ValueError:
            check("unknown init with no publish id blocks reenqueue after restart", True)
        else:
            check("unknown init with no publish id blocks reenqueue after restart", False)
    except AttributeError:
        check("restart recovery supported", False)

print("ALL PASSED" if not fails else f"{len(fails)} FAILED")
sys.exit(bool(fails))
