"""TikTok queue is fail-closed and never auto-posts; no real network."""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["PEAKCUT_DATA"] = tempfile.mkdtemp(prefix="pc-tt-queue-")
os.environ["DATABASE_URL"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import accounts, auth, creators, ctx, db, jobs, posting, server, tiktok_compliance
# Queue-only fixtures use nonexistent media; actual MP4 validation is covered by test_tiktok_integrity.py.
tiktok_compliance.media_fingerprint = lambda path: ("f" * 64, 30.0)
from fastapi import HTTPException

db.init()
fails = []
def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)

INFO = {"creator_username":"qa", "creator_nickname":"QA", "privacy_level_options":["SELF_ONLY"],
        "comment_disabled":True, "duet_disabled":True, "stitch_disabled":True,
        "max_video_post_duration_sec":60}
REVIEW = {"account_id":"acc_tt", "privacy_level":"SELF_ONLY", "caption":"Clip QA #gaming", "allow_comment":False,
          "allow_duet":False, "allow_stitch":False, "commercial_content":False,
          "brand_organic":False, "branded_content":False,
          "music_confirmed":True, "consent":True, "rights_confirmed":True}
accounts._tiktok_creator = lambda acc: INFO
u, _ = auth._create("tt-queue@example.com", "TT Queue", password_hash="x")

with ctx.as_user(u.id):
    accounts._put({"id":"acc_tt", "name":"@qa", "platform":"tiktok", "open_id":"qa-open", "added":time.time()})
    accounts._put({"id":"acc_ig", "name":"@ig", "platform":"instagram", "added":time.time()})
    try:
        visible = server.tiktok_creator_info(account_id="acc_tt")
    except AttributeError:
        check("creator-info endpoint shows nickname without tokens", False)
    else:
        check("creator-info endpoint shows nickname without tokens",
              visible["creator_nickname"] == "QA" and "access_token" not in visible)
    j = jobs.create({"type":"file","path":"","name":"v.mp4"}, {}, enqueue=False)
    (Path(j["dir"]) / "clips").mkdir(exist_ok=True)
    clip = {"id":"clip01", "status":"done", "file":"one.mp4", "cover":"one.jpg",
            "title":"Video", "description":"hi", "hashtags":[], "score":90, "start":0, "end":30}
    j["clips"].append(clip)
    api_clip = {**clip, "id":"clip02"}
    j["clips"].append(api_clip)
    j["status"]="done"
    jobs.save(j)

    try:
        posting.enqueue(j, clip, ["acc_tt"])
    except ValueError:
        check("manual TikTok enqueue without reviewed consent rejected", True)
    else:
        check("manual TikTok enqueue without reviewed consent rejected", False)
    try:
        server.add_posts({"job":j["id"],"clip":api_clip["id"],"accounts":["acc_tt"],"now":True})
    except HTTPException as e:
        check("HTTP API refuses TikTok without review", e.status_code == 400)
    else:
        check("HTTP API refuses TikTok without review", False)

    queued = posting.enqueue(j, clip, ["acc_ig", "acc_tt"], tiktok_review={**REVIEW, "untrusted_extra":"must_not_persist"}, now=False)
    tt = next((p for p in queued if p["platform"] == "tiktok"), None)
    ig = next((p for p in queued if p["platform"] == "instagram"), None)
    check("a reviewed TikTok request is queued", bool(tt))
    check("TikTok snapshot retains server-computed duration", bool(tt) and tt.get("tiktok_review",{}).get("duration_sec") == 30)
    check("TikTok snapshot binds video identity", bool(tt) and tt.get("tiktok_review",{}).get("clip_id") == clip["id"] and tt["tiktok_review"].get("file_name") == clip["file"])
    check("TikTok consent does not leak to Instagram", bool(ig) and not ig.get("tiktok_review"))
    check("TikTok review stores only approved fields", bool(tt) and "untrusted_extra" not in tt.get("tiktok_review", {}))

    legacy = {**tt, "id":"legacy-tt", "status":"cancelled", "tiktok_review":None, "created":time.time()}
    posting._posts.append(legacy)
    try:
        posting.retry("legacy-tt")
    except ValueError:
        check("old TikTok retry without consent rejected", True)
    else:
        check("old TikTok retry without consent rejected", False)

    legacy["status"]="scheduled"
    legacy["tries"]=0
    upload_calls = []
    accounts.tiktok_upload = lambda *args, **kwargs: (upload_calls.append(True) or ("id","url"))
    posting._post(legacy)
    check("legacy queued item cannot hit TikTok upload", not upload_calls)
    check("unapproved item becomes failed instead of retry loop", legacy["status"]=="failed")

    e,_ = creators.lib_add({"name":"Gaming"})
    creators.lib_edit(e["key"], {"ready":True,"autopost":{"on":True,"accounts":["acc_tt","acc_ig"],
                                                   "min_score":50,"gap_min":0,"cap":3}})
    j2 = jobs.create({"type":"file","path":"","name":"auto.mp4"}, {"campaign":e["key"]}, enqueue=False)
    c2 = {**clip, "id":"auto01"}
    j2["clips"].append(c2); j2["status"]="done"; jobs.save(j2)
    posting.on_clip_ready(j2,c2)
    later = [p for p in posting._mine() if p["job"] == j2["id"]]
    check("autopost skips TikTok but keeps Instagram", bool(later) and {p["platform"] for p in later} == {"instagram"})

with ctx.as_user(u.id):
    try:
        posting.enqueue(j, clip, ["acc_tt"], tiktok_review={**REVIEW, "account_id":"wrong-account"})
    except ValueError:
        check("review approval cannot be reused for another TikTok account", True)
    else:
        check("review approval cannot be reused for another TikTok account", False)

    def unavailable(acc):
        raise RuntimeError("fake TikTok creator-info outage")
    accounts._tiktok_creator = unavailable
    try:
        server.add_posts({"job":j["id"],"clip":api_clip["id"],"accounts":["acc_tt"],
                          "tiktok_review":REVIEW})
    except HTTPException as e:
        check("TikTok outage returns controlled 503", e.status_code == 503)
    except RuntimeError:
        check("TikTok outage returns controlled 503", False)
    else:
        check("TikTok outage returns controlled 503", False)

with ctx.as_user(u.id):
    def offline(acc):
        raise accounts.httpx.ConnectError("fake network outage")
    accounts._tiktok_creator = offline
    try:
        server.tiktok_creator_info(account_id="acc_tt")
    except HTTPException as e:
        check("network outage on creator info produces 503", e.status_code == 503)
    except accounts.httpx.RequestError:
        check("network outage on creator info produces 503", False)
    else:
        check("network outage on creator info produces 503", False)

    saved = jobs.get(j["id"])
    edited = next(c for c in saved["clips"] if c["id"] == clip["id"])
    edited["version"] = 99
    jobs.save(saved)
    upload_calls.clear()
    tt["status"] = "scheduled"
    posting._post(tt)
    check("a remade clip cannot reuse old TikTok consent", tt["status"] == "failed" and not upload_calls)

print("ALL PASSED" if not fails else f"{len(fails)} FAILED")
sys.exit(bool(fails))
