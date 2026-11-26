"""TikTok Desktop OAuth PKCE regression: no network, no real account or token."""
import hashlib
import os
import re
import shutil
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlparse

TEST_DATA = tempfile.mkdtemp(prefix="pc-tt-pkce-")
os.environ["PEAKCUT_DATA"] = TEST_DATA
os.environ.update(PEAKCUT_PUBLIC_URL="http://127.0.0.1:8765", PEAKCUT_TIKTOK_DESKTOP="1")
sys.path.insert(0, ".")
from studio import accounts, config, ctx

errors = []
def check(name, actual, wanted=True):
    good = wanted(actual) if callable(wanted) else actual == wanted
    print(("PASS " if good else "FAIL ") + name + ("" if good else f" got {actual!r}"))
    if not good:
        errors.append(name)

accounts.app_keys = lambda name: ("test-key-1234", "test-secret-5678")
accounts._tiktok_creator = lambda acc: {"creator_username": "qa_tester"}
saved, token_forms = [], []
accounts._put = lambda acc: saved.append(acc.copy())

class Response:
    status_code = 200
    text = ""
    def json(self):
        return {"access_token": "fake-access", "refresh_token": "fake-refresh",
                "expires_in": 7200, "open_id": "qa-open", "scope": "user.info.basic,video.publish"}
def post(url, data=None, headers=None, timeout=None):
    token_forms.append(data.copy())
    return Response()
accounts.httpx.post = post

with ctx.as_user("qa-user"):
    link = urlparse(accounts.connect_url("tiktok"))
    query = parse_qs(link.query)
    state = query["state"][0]
    proof = accounts._states[state][3]
    check("Desktop returns local callback", query["redirect_uri"], ["http://127.0.0.1:8765/oauth/tiktok/callback"])
    check("desktop PKCE flag advertised", accounts.apps_public()["tiktok"]["desktop"])
    check("PKCE verifier satisfies RFC length and alphabet", bool(re.fullmatch(r"[A-Za-z0-9_-]{43,128}", proof)))
    check("PKCE challenge uses TikTok SHA256 hex", query["code_challenge"],
          [hashlib.sha256(proof.encode()).hexdigest()])
    check("method S256", query["code_challenge_method"], ["S256"])
    account = accounts.connect_finish("tiktok", "fake-code", state)
    check("account connected by fake token exchange", account["name"], "@qa_tester")
    check("token exchange binds PKCE verifier", token_forms[-1]["code_verifier"], proof)
    check("token exchange binds local redirect", token_forms[-1]["redirect_uri"], query["redirect_uri"][0])
    check("verifier never appears in browser parameters", "code_verifier" in query, False)
    try:
        accounts.connect_finish("tiktok", "fake-code", state)
    except ValueError:
        reused = False
    else:
        reused = True
    check("callback state is single use", reused, False)

    first = parse_qs(urlparse(accounts.connect_url("tiktok")).query)["state"][0]
    second = parse_qs(urlparse(accounts.connect_url("tiktok")).query)["state"][0]
    first_proof, second_proof = accounts._states[first][3], accounts._states[second][3]
    check("two overlapping logins have distinct PKCE verifiers", first_proof != second_proof)
    accounts.connect_finish("tiktok", "second-code", second)
    check("out-of-order callback uses second verifier", token_forms[-1]["code_verifier"], second_proof)
    accounts.connect_finish("tiktok", "first-code", first)
    check("other callback keeps its own verifier", token_forms[-1]["code_verifier"], first_proof)
    other = parse_qs(urlparse(accounts.connect_url("tiktok")).query)["state"][0]
with ctx.as_user("different-person"):
    try:
        accounts.connect_finish("tiktok", "x", other)
    except ValueError:
        wrong_user_rejected = True
    else:
        wrong_user_rejected = False
check("wrong user cannot finish OAuth", wrong_user_rejected)
with ctx.as_user("qa-user"):
    expired = parse_qs(urlparse(accounts.connect_url("tiktok")).query)["state"][0]
    prior = accounts._states[expired]
    accounts._states[expired] = (prior[0], time.time() - 901, prior[2], prior[3])
    try:
        accounts.connect_finish("tiktok", "x", expired)
    except ValueError:
        expired_rejected = True
    else:
        expired_rejected = False
    check("expired PKCE challenge refused", expired_rejected)
    config.PUBLIC_URL = "https://clips.example.com"
    try:
        accounts.connect_url("tiktok")
    except ValueError:
        public_rejected = True
    else:
        public_rejected = False
    check("Desktop rejects non-loopback redirect", public_rejected)
    check("invalid redirect is not advertised as Desktop-ready", accounts.apps_public()["tiktok"]["desktop"], False)
    check("invalid Desktop URL receives explicit warning", accounts.apps_public()["tiktok"]["desktop_invalid"])
    config.PUBLIC_URL = "http://127.0.0.1:8765"
    os.environ["PEAKCUT_TIKTOK_DESKTOP"] = "0"
    old = parse_qs(urlparse(accounts.connect_url("tiktok")).query)
    check("Web fallback has no PKCE fields", "code_challenge" in old, False)
    check("Web fallback flag disabled", accounts.apps_public()["tiktok"]["desktop"], False)

print("ALL PASSED" if not errors else f"{len(errors)} failures")
shutil.rmtree(TEST_DATA, ignore_errors=True)
sys.exit(bool(errors))
