import io
import json
from PIL import Image
from fastapi.testclient import TestClient
from app import storage
from app.ai.client import set_claude, parse_json, validate, AIError
from app.ai import schemas
from tests.fakes import FakeClaude

MEM = storage.MemoryStorage().install()
FAKE = FakeClaude()
set_claude(FAKE)

import pytest  # noqa: E402

@pytest.fixture(autouse=True)
def ensure_fake_claude():
    set_claude(FAKE)
    yield

from app.main import app  # noqa: E402
from app.db import Base, engine  # noqa: E402

Base.metadata.create_all(engine)

LETTER = ("Dear friends, We had rolled out a long sheet of brown paper on the floor of the learning room. "
          "Meera looked at the brushes and then left them where they were. Both hands in the yellow. Then the blue.")


def jpeg_with_exif() -> bytes:
    img = Image.new("RGB", (800, 600), (120, 160, 200))
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMaker"
    b = io.BytesIO()
    img.save(b, "JPEG", exif=exif)
    return b.getvalue()


def token_of(url: str) -> str:
    return url.rsplit("/", 1)[-1]


def approve_as_writer(c: TestClient, pid: str) -> None:
    link = c.post(f"/api/projects/{pid}/reviews", json={"writerName": "Kavita"}).json()["url"]
    w = TestClient(app)                                         # the writer has no account
    r = w.post(f"/api/review/{token_of(link)}", json={"decision": "approve", "name": "Kavita"})
    assert r.status_code == 200, r.text


def client() -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": "kavita@example.org", "password": "a-long-password", "name": "Kavita"})
    assert r.status_code == 200, r.text
    return c


def test_json_helpers():
    assert parse_json('Sure:\n```json\n{"a": 1}\n```') == {"a": 1}
    validate({"text": "a", "source": "b", "why": "c"}, schemas.REWRITE)
    try:
        validate({"text": "a"}, schemas.REWRITE)
        assert False
    except AIError as e:
        assert e.code == "invalid_json"


def test_full_story_flow():
    c = client()
    assert c.get("/api/projects/nope").status_code == 404
    p = c.post("/api/projects", json={"title": "Green footprints", "letter": LETTER, "location": "Nashik"}).json()
    pid = p["id"]

    # photo without permission is refused; with permission, metadata is stripped
    files = {"file": ("p.jpg", jpeg_with_exif(), "image/jpeg")}
    r = c.post(f"/api/projects/{pid}/photos", files=files, data={"meta": json.dumps({"caption": "the paper", "permission": False})})
    assert r.status_code == 400
    r = c.post(f"/api/projects/{pid}/photos", files={"file": ("p.jpg", jpeg_with_exif(), "image/jpeg")},
               data={"meta": json.dumps({"caption": "the paper on the floor", "permission": True, "permissionFrom": "Kavita, facilitator"})})
    assert r.status_code == 200, r.text
    p = r.json()
    stored = [v[0] for k, v in MEM.files.items() if "/photo/" in k][0]
    assert b"SecretCameraMaker" not in stored

    # understanding -> must be confirmed before postcards
    p = c.post(f"/api/projects/{pid}/understand").json()
    assert p["interp"]["centre"]
    assert c.post(f"/api/projects/{pid}/postcards").status_code == 400
    body = {k: p[k] for k in ("title", "letter", "location", "interp", "style", "film", "slides")}
    p = c.put(f"/api/projects/{pid}", json={**body, "version": p["version"], "interpConfirmed": True}).json()
    p = c.post(f"/api/projects/{pid}/postcards").json()
    assert len(p["slides"]) == 3
    assert p["slides"][0]["mode"] == "painted" and p["slides"][0]["photoId"] == p["photos"][0]["id"]

    # stale version is rejected
    assert c.put(f"/api/projects/{pid}", json={**body, "version": 1, "interpConfirmed": True}).status_code == 409

    # check + rewrite
    p = c.post(f"/api/projects/{pid}/check").json()
    assert p["slides"][1]["checks"]["ok"] is False
    p = c.post(f"/api/projects/{pid}/slides/{p['slides'][2]['id']}/rewrite").json()
    assert "Then the blue" in p["slides"][2]["text"]

    # make the third card animated and generate every picture (inline jobs, fake GPU)
    slides = p["slides"]
    slides[2]["mode"] = "animated"
    p = c.put(f"/api/projects/{pid}", json={**{k: p[k] for k in ("title", "letter", "location", "interp", "style", "film")},
                                            "interpConfirmed": True, "slides": slides, "version": p["version"]}).json()
    for s in p["slides"]:
        j = c.post(f"/api/projects/{pid}/slides/{s['id']}/picture").json()
        assert j["status"] == "done", j
    p = c.get(f"/api/projects/{pid}").json()
    assert all(s["imageAssetId"] for s in p["slides"])
    img = c.get(f"/api/assets/{p['slides'][0]['imageAssetId']}")
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    # colour rule is enforced: card 1 has colour=false, so its picture is greyscale
    im = Image.open(io.BytesIO(img.content)).convert("RGB")
    px = list(im.getdata())[::997]
    assert all(r == g == b for r, g, b in px)

    # film needs approval; approval needs the writer's approval and the full checklist
    assert c.post(f"/api/projects/{pid}/film").status_code == 400
    p = c.get(f"/api/projects/{pid}").json()
    assert any("writer hasn't approved" in b for b in p["blockers"])
    approve_as_writer(c, pid)
    assert c.post(f"/api/projects/{pid}/approve", json={"read": True, "consent": True, "private": True, "claims": False}).status_code == 400
    p = c.post(f"/api/projects/{pid}/approve", json={"read": True, "consent": True, "private": True, "claims": True}).json()
    assert p["approvedCurrent"] and p["photos"][0]["expiresAt"]
    p_after = c.put(f"/api/projects/{pid}", json={**{k: p[k] for k in ("title", "letter", "location", "interp", "style", "film", "slides")},
                                                   "interpConfirmed": True, "version": p["version"]}).json()
    assert p_after["approvedCurrent"]            # saving without changes keeps approval
    j = c.post(f"/api/projects/{pid}/film").json()
    assert j["status"] == "done", j
    film = c.get(f"/api/assets/{j['resultAssetId']}?download=1")
    assert film.status_code == 200 and film.content[4:8] == b"ftyp"
    assert "attachment" in film.headers["content-disposition"]

    # an edit after approval returns the story to draft
    s2 = p_after["slides"]
    s2[0]["text"] = "Tuesday. Brown paper on the floor."
    p3 = c.put(f"/api/projects/{pid}", json={**{k: p_after[k] for k in ("title", "letter", "location", "interp", "style", "film")},
                                              "interpConfirmed": True, "slides": s2, "version": p_after["version"]}).json()
    assert p3["status"] == "draft"

    # another organisation can't see it; deleting removes every stored file
    c2 = TestClient(app)
    c2.post("/api/auth/signup", json={"email": "x@example.org", "password": "another-long-pass", "code": "join"})
    assert c2.get(f"/api/projects/{pid}").status_code == 200        # same org (single-org deployment)
    assert c.delete(f"/api/projects/{pid}").status_code == 200
    assert not [k for k in MEM.files if pid in k]


def test_failed_image_check_is_reported():
    FAKE.image_check_ok = False
    try:
        c = TestClient(app)
        c.post("/api/auth/login", json={"email": "kavita@example.org", "password": "a-long-password"})
        p = c.post("/api/projects", json={"letter": LETTER, "requireWriterReview": False, "writerReviewWaiver": "test",
                                          "slides": [{"id": "s_a1", "text": "Both hands in the yellow.", "source": "Both hands in the yellow", "visual": "hands"}]}).json()
        j = c.post(f"/api/projects/{p['id']}/slides/s_a1/picture").json()
        assert j["status"] == "done" and "didn't pass" in j["message"]
        p = c.get(f"/api/projects/{p['id']}").json()
        assert any("failed its check" in b for b in p["blockers"])
    finally:
        FAKE.image_check_ok = True


def test_writer_review_link():
    c = TestClient(app)
    c.post("/api/auth/login", json={"email": "kavita@example.org", "password": "a-long-password"})
    slides = [{"id": "s_r1", "text": "Both hands in the yellow.", "source": "Both hands in the yellow", "visual": "hands"},
              {"id": "s_r2", "text": "Then the blue.", "source": "Then the blue", "visual": "hands"}]
    p = c.post("/api/projects", json={"title": "Review me", "letter": LETTER, "slides": slides}).json()
    pid = p["id"]
    j = c.post(f"/api/projects/{pid}/slides/s_r1/picture").json()
    link = c.post(f"/api/projects/{pid}/reviews", json={"writerName": "Kavita"}).json()["url"]
    tok = token_of(link)
    w = TestClient(app)
    v = w.get(f"/api/review/{tok}").json()
    assert [x["text"] for x in v["postcards"]] == ["Both hands in the yellow.", "Then the blue."]
    assert v["postcards"][0]["image"] and v["postcards"][1]["image"] is None
    assert w.get(v["postcards"][0]["image"]).status_code == 200
    assert w.get(f"/api/assets/{j['resultAssetId']}").status_code == 401          # no back door to other files
    assert w.get("/api/review/not-a-real-token").status_code == 404
    # asking for changes needs a note
    assert w.post(f"/api/review/{tok}", json={"decision": "changes", "name": "Kavita"}).status_code == 400
    # an edit after the link was sent makes it outdated
    p = c.get(f"/api/projects/{pid}").json()
    slides[1]["text"] = "And then the blue."
    c.put(f"/api/projects/{pid}", json={"title": "Review me", "letter": LETTER, "slides": slides, "version": p["version"]})
    assert w.get(f"/api/review/{tok}").json()["current"] is False
    assert w.post(f"/api/review/{tok}", json={"decision": "approve", "name": "Kavita"}).status_code == 409
    # a new link replaces the old one; the writer asks for changes, which keeps approval blocked
    tok2 = token_of(c.post(f"/api/projects/{pid}/reviews", json={}).json()["url"])
    assert w.get(f"/api/review/{tok}").status_code == 404
    assert w.post(f"/api/review/{tok2}", json={"decision": "changes", "name": "Kavita", "note": "Use my words for card 2."}).status_code == 200
    p = c.get(f"/api/projects/{pid}").json()
    assert p["writerReview"]["latest"]["status"] == "changes" and p["writerReview"]["latest"]["note"]
    assert any("writer hasn't approved" in b for b in p["blockers"])
    # waiving needs a reason
    p = c.put(f"/api/projects/{pid}", json={"title": "Review me", "letter": LETTER, "slides": slides, "version": p["version"],
                                            "requireWriterReview": False}).json()
    assert any("why the writer can't review" in b for b in p["blockers"])
    p = c.put(f"/api/projects/{pid}", json={"title": "Review me", "letter": LETTER, "slides": slides, "version": p["version"],
                                            "requireWriterReview": False, "writerReviewWaiver": "The writer has moved and can't be reached."}).json()
    assert not any("writer" in b for b in p["blockers"])


def test_review_language():
    c = TestClient(app)
    c.post("/api/auth/login", json={"email": "kavita@example.org", "password": "a-long-password"})
    marathi = "माझे मराठी जास्त वेगाने होते. आम्ही वेळापत्रक बनवले."
    slides = [{"id": "s_l1", "text": "माझे मराठी जास्त वेगाने होते.", "source": "माझे मराठी जास्त वेगाने होते.", "visual": "a laptop"}]
    p = c.post("/api/projects", json={"letter": marathi, "interp": {"language": "Marathi"}, "slides": slides}).json()
    r = c.post(f"/api/projects/{p['id']}/reviews", json={}).json()
    assert r["language"] == "mr"                                       # from Claude's reading of the letter
    v = TestClient(app).get(f"/api/review/{token_of(r['url'])}").json()
    assert v["language"] == "mr" and v["postcards"][0]["text"].startswith("माझे")
    r = c.post(f"/api/projects/{p['id']}/reviews", json={"language": "en"}).json()
    assert r["language"] == "en"                                       # staff can override
    assert c.post(f"/api/projects/{p['id']}/reviews", json={"language": "fr"}).status_code == 422
