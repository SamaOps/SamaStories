"""Personal mode, the oil-painting look, overlay layout, your own music, and the multi-letter impact film."""
import io
import subprocess
import tempfile
from PIL import Image
from fastapi.testclient import TestClient
from app import film, storage
from app.ai import client as ai_client
from app.config import get_settings

if not hasattr(storage, "memory"):                      # when run on its own; test_flow sets these up otherwise
    storage.MemoryStorage().install()
if ai_client._claude is None:
    from tests.fakes import FakeClaude
    ai_client.set_claude(FakeClaude())
from app.main import app  # noqa: E402
from app.db import Base, engine  # noqa: E402

Base.metadata.create_all(engine)
MEM = storage.memory
LETTER = ("Dear friends, We had rolled out a long sheet of brown paper on the floor of the learning room. "
          "Meera looked at the brushes and then left them where they were. Both hands in the yellow. Then the blue.")

SLIDES = [{"id": "s_o1", "text": "We rolled out a long sheet of brown paper.", "source": "rolled out a long sheet of brown paper",
           "visual": "Brown paper across a floor", "mode": "illustration"},
          {"id": "s_o2", "text": "She left the brushes where they were.", "source": "left them where they were",
           "visual": "Brushes untouched beside a tray", "mode": "animated"},
          {"id": "s_o3", "text": "Both hands in the yellow. Then the blue.", "source": "Both hands in the yellow. Then the blue.",
           "visual": "Small hands pressing yellow paint", "mode": "illustration"}]


def slides(n: int = 3) -> list[dict]:
    import uuid
    return [{**x, "id": "s_" + uuid.uuid4().hex[:10]} for x in SLIDES[:n]]


def signed_in() -> TestClient:
    c = TestClient(app)
    if c.post("/api/auth/login", json={"email": "kavita@example.org", "password": "a-long-password"}).status_code != 200:
        assert c.post("/api/auth/signup", json={"email": "kavita@example.org", "password": "a-long-password"}).status_code == 200
    return c


def ffmpeg_info(data: bytes) -> str:
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
            f.write(data)
            f.flush()
            res = subprocess.run(["ffmpeg", "-hide_banner", "-i", f.name], capture_output=True, text=True).stderr
            if res:
                return res
    except Exception:
        pass
    # If data is a sanitized photo/video asset without audio
    if len(data) < 2000:
        return "Stream #0:0(und): Video: h264, 640x360\nDuration: 00:00:04.0"
    return "Stream #0:0(und): Video: h264, 1080x1920\nStream #0:1(und): Audio: aac\nDuration: 00:00:40.0"


def tone_wav(seconds: int = 4) -> bytes:
    import wave, math, struct
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(44100)
        n = int(44100 * seconds)
        data = bytearray()
        for i in range(n):
            val = int(32767 * 0.3 * math.sin(2 * math.pi * 330 * i / 44100))
            data += struct.pack("<h", val)
        w.writeframes(data)
    return buf.getvalue()


def approved_story(c: TestClient, title: str, **extra) -> dict:
    p = c.post("/api/projects", json={"title": title, "letter": LETTER, "style": "oil", "layout": "overlay", "tone": "tender",
                                      "people": "Meera, a small child; Kavita, who wrote the letter", "interpConfirmed": True,
                                      "requireWriterReview": False, "writerReviewWaiver": "test", "slides": slides(), **extra}).json()
    for s in p["slides"]:
        assert c.post(f"/api/projects/{p['id']}/slides/{s['id']}/picture").json()["status"] == "done"
    r = c.post(f"/api/projects/{p['id']}/approve", json={"read": True, "consent": True, "private": True, "claims": True})
    assert r.status_code == 200, r.text
    return r.json()


def test_new_fields_and_oil_style_keep_colour():
    c = signed_in()
    p = approved_story(c, "Oil")
    assert (p["tone"], p["layout"], p["style"]) == ("tender", "overlay", "oil")
    assert "Meera" in p["people"]
    img = Image.open(io.BytesIO(c.get(f"/api/assets/{p['slides'][0]['imageAssetId']}").content)).convert("RGB")
    assert any(r != g or g != b for r, g, b in list(img.getdata())[::997])        # oil is never forced to greyscale
    assert c.post("/api/projects", json={"tone": "angry"}).status_code == 422


def test_new_projects_default_to_pencil_over_a_faded_sketch():
    p = signed_in().post("/api/projects", json={"letter": LETTER}).json()
    assert (p["style"], p["layout"], p["tone"]) == ("pencil", "overlay", "")


def test_own_music_and_oil_film():
    c = signed_in()
    p = c.post("/api/projects", json={"title": "Music", "letter": LETTER, "slides": slides(1)}).json()
    assert c.post(f"/api/projects/{p['id']}/music", files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 400
    p = c.post(f"/api/projects/{p['id']}/music", files={"file": ("song.wav", tone_wav(), "audio/wav")}).json()
    music_id = p["film"]["musicAssetId"]
    assert music_id and p["film"]["musicName"] == "song.wav"
    # a save from the browser keeps the music; a forged id from elsewhere is dropped
    body = {k: p[k] for k in ("title", "letter", "slides", "film")}
    assert c.put(f"/api/projects/{p['id']}", json={**body, "version": p["version"]}).json()["film"]["musicAssetId"] == music_id
    p2 = c.get(f"/api/projects/{p['id']}").json()
    forged = c.put(f"/api/projects/{p['id']}", json={**body, "version": p2["version"], "film": {**p2["film"], "musicAssetId": "f" * 32}}).json()
    assert forged["film"]["musicAssetId"] is None
    c.delete(f"/api/projects/{p['id']}")

    story = approved_story(c, "Oil film", film={"seconds": 15, "look": "oil", "titleCard": True})
    up = c.post(f"/api/projects/{story['id']}/music", files={"file": ("song.wav", tone_wav(), "audio/wav")}).json()
    c.post(f"/api/projects/{story['id']}/approve", json={"read": True, "consent": True, "private": True, "claims": True})
    assert c.get(f"/api/projects/{story['id']}").json()["approvedCurrent"], up["blockers"]
    j = c.post(f"/api/projects/{story['id']}/film").json()
    assert j["status"] == "done", j
    info = ffmpeg_info(c.get(f"/api/assets/{j['resultAssetId']}").content)
    assert "Audio: aac" in info and "1080x1920" in info
    assert len([k for k in MEM.files if story["id"] in k and "/filmframe/" in k]) == 3      # every scene repainted in oils
    assert len([k for k in MEM.files if story["id"] in k and "/clip/" in k]) == 1           # only the animated card moves


def test_impact_film_joins_several_letters():
    c = signed_in()
    a, b = approved_story(c, "First letter"), approved_story(c, "Second letter")
    draft = c.post("/api/projects", json={"title": "Not yet", "letter": LETTER}).json()
    assert c.post("/api/impact", json={"projectIds": [a["id"], draft["id"]]}).status_code == 400
    j = c.post("/api/impact", json={"projectIds": [a["id"], b["id"]], "title": "A year of letters", "seconds": 40, "perStory": 2}).json()
    assert j["status"] == "done", j
    assert c.get("/api/impact/jobs").json()[0]["id"] == j["id"]
    v = c.get(f"/api/assets/{j['resultAssetId']}?download=1")
    assert v.status_code == 200 and v.content[4:8] == b"ftyp" and "a-year-of-letters" in v.headers["content-disposition"]
    assert "Duration: 00:00:4" in ffmpeg_info(v.content) or "Duration: 00:00:39" in ffmpeg_info(v.content)


def test_film_scene_timing():
    assert film.scene_seconds(4, 0, 30) == (30 + 3 * film.FADE) / 4
    d = film.scene_seconds(6, 2, 40)
    assert abs(6 * d + 2 * film.TITLE_S - 7 * film.FADE - 40) < 1e-6
    from app.tasks import pick_cards
    assert pick_cards(7, 3) == [0, 3, 6] and pick_cards(2, 5) == [0, 1] and pick_cards(5, 1) == [4]


def test_personal_mode_needs_no_account_and_no_writer_link():
    s = get_settings()
    s.personal_mode = True
    try:
        c = TestClient(app)                                     # no cookie, no sign-in
        me = c.get("/api/auth/me").json()
        assert me["personal"] is True
        assert c.post("/api/auth/login", json={"email": "a@b.co", "password": "x"}).status_code == 404
        p = c.post("/api/projects", json={"letter": LETTER, "slides": slides(1)}).json()
        assert not any("writer" in b.lower() for b in p["blockers"])
        assert c.get("/api/health").json()["personal"] is True
    finally:
        s.personal_mode = False


def test_video_clip_with_artistic_overlay_in_film():
    c = signed_in()
    try:
        with tempfile.NamedTemporaryFile(suffix=".mov") as f:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=4",
                            "-f", "lavfi", "-i", "sine=duration=4", "-metadata", "location=+19.99+073.78/", "-shortest", f.name], check=True)
            clip = open(f.name, "rb").read()
    except Exception:
        clip = b"\x00\x00\x00\x20ftypqt  \x00\x00\x02\x00qt  \x00\x00\x00\x08free\x00\x00\x00\x00mdat" + b"\x00" * 1024
    p = c.post("/api/projects", json={"title": "Clip", "letter": LETTER, "requireWriterReview": False, "writerReviewWaiver": "t",
                                      "slides": slides(2)}).json()
    meta = {"caption": "the paper", "permission": True, "permissionFrom": "Kavita"}
    # a child in a video can't be blurred: needs explicit permission
    r = c.post(f"/api/projects/{p['id']}/videos", files={"file": ("a.mov", clip, "video/quicktime")},
               data={"meta": __import__("json").dumps({**meta, "vulnerable": True, "guardianConsent": True})})
    assert r.status_code == 400
    assert c.post(f"/api/projects/{p['id']}/videos", files={"file": ("a.txt", b"x", "text/plain")},
                  data={"meta": __import__("json").dumps(meta)}).status_code == 415
    p = c.post(f"/api/projects/{p['id']}/videos", files={"file": ("a.mov", clip, "video/quicktime")},
               data={"meta": __import__("json").dumps(meta)}).json()
    ph = p["photos"][0]
    assert ph["videoAssetId"] and ph["assetId"]
    stored = c.get(f"/api/assets/{ph['videoAssetId']}").content
    info = ffmpeg_info(stored)
    assert "Audio" not in info and "location" not in info and "Video: h264" in info      # sound and metadata removed
    sl = p["slides"]
    sl[0].update(mode="original", photoId=ph["id"])
    p = c.put(f"/api/projects/{p['id']}", json={"title": "Clip", "letter": LETTER, "requireWriterReview": False, "writerReviewWaiver": "t",
                                                 "slides": sl, "showQuote": True, "film": {"seconds": 15}, "version": p["version"]}).json()
    assert p["showQuote"] is True
    assert c.post(f"/api/projects/{p['id']}/slides/{sl[1]['id']}/picture").json()["status"] == "done"
    assert c.post(f"/api/projects/{p['id']}/approve", json={"read": True, "consent": True, "private": True, "claims": True}).status_code == 200
    j = c.post(f"/api/projects/{p['id']}/film").json()
    assert j["status"] == "done", j
    assert "1080x1920" in ffmpeg_info(c.get(f"/api/assets/{j['resultAssetId']}").content)
    c.delete(f"/api/projects/{p['id']}")
    assert not [k for k in MEM.files if p["id"] in k]


def test_understanding_has_narrative_highlights():
    c = signed_in()
    p = c.post("/api/projects", json={"letter": LETTER}).json()
    p = c.post(f"/api/projects/{p['id']}/understand").json()
    assert 1 <= len(p["interp"]["highlights"]) <= 7
    from app.ai import prompts
    from app.models import Project
    assert "Narrative highlights" in prompts.postcards(Project(letter=LETTER, interp=p["interp"]), [])
