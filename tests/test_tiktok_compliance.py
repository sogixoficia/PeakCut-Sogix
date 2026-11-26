"""TikTok per-video privacy and consent compliance; synthetic creator data, no network."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import tiktok_compliance as tc

INFO = {
    "creator_username": "conta_teste", "creator_nickname": "Blaze Electric",
    "privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY"],
    "comment_disabled": False, "duet_disabled": True, "stitch_disabled": False,
    "max_video_post_duration_sec": 60,
}
GOOD = {
    "privacy_level": "SELF_ONLY", "caption": "Clip original #gaming",
    "allow_comment": False, "allow_duet": False, "allow_stitch": False,
    "brand_organic": False, "branded_content": False,
    "music_confirmed": True, "consent": True, "rights_confirmed": True,
    "duration_sec": 30,  # server-calculated from the rendered clip, never from the browser
}
failures = []

def check(name, condition):
    print(("PASS " if condition else "FAIL ") + name)
    if not condition:
        failures.append(name)

def rejects(**changes):
    payload = {**GOOD, **changes}
    try:
        tc.validate_review(INFO, 30, payload)
    except ValueError:
        return True
    return False

valid = tc.validate_review(INFO, 30, GOOD)
check("explicit choice accepted", valid["privacy_level"] == "SELF_ONLY")
check("explicit interactions disabled in API", valid["disable_comment"] and valid["disable_duet"] and valid["disable_stitch"])
check("TikTok nickname exposed but no credentials", tc.sanitized_creator_info(INFO)["creator_nickname"] == "Blaze Electric")
check("privacy must be selected", rejects(privacy_level=""))
check("privacy must belong to creator options", rejects(privacy_level="FOLLOWER_OF_CREATOR"))
check("consent required", rejects(consent=False))
check("music acknowledgement required", rejects(music_confirmed=False))
check("rights declaration required", rejects(rights_confirmed=False))
check("duet disabled by creator is enforced", rejects(allow_duet=True))
check("commercial selection required if enabled", rejects(commercial_content=True))
check("paid partnership incompatible with private", rejects(commercial_content=True, branded_content=True))
check("own-brand label allowed privately", tc.validate_review(INFO, 30, {**GOOD, "commercial_content": True, "brand_organic": True})["brand_organic_toggle"])
_reject_duration = False
try:
    tc.validate_review(INFO, 61, GOOD)
except ValueError:
    _reject_duration = True
check("duration over creator maximum rejected", _reject_duration)
try:
    tc.validate_review({**INFO, "privacy_level_options": []}, 30, GOOD)
except ValueError:
    check("missing privacy choices fail closed", True)
else:
    check("missing privacy choices fail closed", False)
check("caption above API limit rejected", rejects(caption="x" * 2201))
try:
    info = tc.sanitized_creator_info({**INFO, "privacy_level_options": None})
    check("null privacy list becomes no allowed choices", info["privacy_level_options"] == [])
except (TypeError, ValueError):
    check("null privacy list becomes no allowed choices", False)

from studio import accounts
captured = []
accounts._tiktok_creator = lambda account: INFO

def fake_post(account, endpoint, body, why):
    captured.append({"endpoint": endpoint, "body": body})
    raise RuntimeError("stop before external upload")
accounts._tt_post = fake_post

try:
    accounts.tiktok_upload({"id": "qa", "platform": "tiktok"}, Path(__file__), GOOD["caption"], None)
except ValueError:
    check("upload rejects missing review before network", not captured)
except RuntimeError:
    check("upload rejects missing review before network", False)
else:
    check("upload rejects missing review before network", False)

try:
    accounts.tiktok_upload({"id": "qa", "platform": "tiktok"}, Path(__file__), GOOD["caption"], GOOD)
except RuntimeError:
    pass
check("uploaded privacy matches reviewed choice", bool(captured) and captured[-1]["body"]["post_info"]["privacy_level"] == "SELF_ONLY")
check("API turns off interactions by default", bool(captured) and captured[-1]["body"]["post_info"]["disable_comment"] is True)
check("API includes both commercial flags", bool(captured) and "brand_content_toggle" in captured[-1]["body"]["post_info"] and "brand_organic_toggle" in captured[-1]["body"]["post_info"])

print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
sys.exit(bool(failures))
