from fastapi.testclient import TestClient
from app.ai import prompts, schemas
from app.ai.client import set_claude
from tests.fakes import FakeClaude

FAKE = FakeClaude()
set_claude(FAKE)

from app.main import app
from app.db import Base, engine

Base.metadata.create_all(engine)

REFERENCE_LETTER = """My dear baby,

You are asleep beside me. I can hear each breath, slow and certain, and it is one of those Sunday mornings that leaves room for the mind to wander.

A little while ago I came across a woman who calls herself a bubbleologist. She has built an entire business around bubbles, these magnificent, impossible bubble shows. And somewhere in reading about her, I was carried back to my own childhood.
Bubbles were the first thing that made me believe magic was real.

I was a young girl in a tier-2 town in India. Back then, a bubble was just a toy, something that made me happy for a few fleeting moments and was gone. I never thought of it as anything more. And yet it became one of the first gifts I ever gave you.

Every time I watch your face light up at them, I go back to that little girl. Little Manisha. How does something so simple create the same awe, generation after generation?
And then the thought went somewhere deeper.
Why did it never occur to me to build around the very thing that once made me happiest? Why aren't more people in India doing this?
I sat with that question, and I realised the answer is not only about money.

Yes, for many of the children and women we work with at Sama, lakhs of them, wonder is a luxury they cannot afford to hold. When you are trying to put food on someone's plate, joy for its own sake is a door that was never opened for you.
But it is more than poverty. It is a mindset. Somewhere along the way, we in India learned to treat wonder as unserious. Play is what you outgrow. Building for happiness is not counted as real work. So even those of us who had the means to imagine it rarely thought to. The privilege of wonder is missing at the top too, just in a quieter way.
So, my princess, here is what I want.

I want to fill your life with happy moments. I want to give you an ecosystem where you can create and build simply for the joy of it, where wonder is not a luxury or a distraction, but a legitimate place to begin.
And I want to do the very same for every child of Sama.
That is the work I want to give my life to. For you, and because of you, for all of them.
With all my love,
Ma"""


def test_v3_pipeline():
    c = TestClient(app)
    c.post("/api/auth/signup", json={"email": "manisha@example.org", "password": "secure-password-123", "name": "Manisha", "code": "join"})

    # 1. Create project with reference letter
    p = c.post("/api/projects", json={
        "title": "The First Magic",
        "letter": REFERENCE_LETTER,
        "location": "Mumbai",
        "tone": "reflective"
    }).json()
    pid = p["id"]

    # 2. Stage A: Read the soul (Understand)
    p = c.post(f"/api/projects/{pid}/understand").json()
    assert p["interp"] is not None
    interp = p["interp"]
    assert interp.get("emotional_centre") or interp.get("centre")
    assert interp.get("the_turn") or interp.get("key_moment")
    assert "emotional_character" in interp

    # Confirm understanding
    c.put(f"/api/projects/{pid}", json={**p, "interpConfirmed": True})

    # 3. Stage B: Three Visual Interpretations
    p = c.post(f"/api/projects/{pid}/interpretations").json()
    assert "interpretations" in p
    assert len(p["interpretations"]) == 3
    styles = [it["style"] for it in p["interpretations"]]
    assert "storybook" in styles
    assert "living_canvas" in styles
    assert "literary_minimalism" in styles

    # 4. Stage C: Write Postcards for chosen interpretation
    p = c.post(f"/api/projects/{pid}/postcards", json={"style": "storybook", "pencil": False}).json()
    assert len(p["slides"]) == 3
    assert p["style"] == "storybook"

    # 5. Stage E: Editor Check and Banned Phrase Detection
    # Update slide 0 text with a banned phrase
    p["slides"][0]["text"] = "A heartwarming journey that changed lives."
    put_res = c.put(f"/api/projects/{pid}", json=p)
    assert put_res.status_code == 200, put_res.text

    res = c.post(f"/api/projects/{pid}/check").json()
    # Card 1 should fail due to banned generic phrases
    assert res["slides"][0]["checks"]["ok"] is False
    assert "generic phrase" in res["slides"][0]["checks"]["issue"].lower()


def test_banned_phrases_list():
    assert "journey" in prompts.BANNED_PHRASES
    assert "empower" in prompts.BANNED_PHRASES
    assert "heartwarming" in prompts.BANNED_PHRASES
    assert "brighter future" in prompts.BANNED_PHRASES


def test_style_system_specs():
    for st in ["storybook", "vintage_postcard", "living_canvas", "illustrated_travelogue", "literary_minimalism", "botanical_scrapbook"]:
        assert st in prompts.STYLE_TEXT


def test_pencil_variant_and_oil_generation():
    from app.models import Project, Slide
    from app import tasks

    proj_pencil = Project(title="Pencil Test", style="storybook", pencil=True)
    sl = Slide(visual="A child sleeping under morning sunlight", text="Soft breathing in morning", colour=True)

    # 1. Full colour should be disabled when pencil mode is active
    assert tasks.full_colour(proj_pencil, sl) is False

    # 2. Pencil prompt should enforce fine-art graphite and monochrome
    suffix_pencil = tasks.style_suffix(proj_pencil, sl, [])
    assert "graphite pencil" in suffix_pencil.lower()
    assert "monochrome" in suffix_pencil.lower()

    # 3. Oil/Living canvas style should inject rich impasto and chiaroscuro
    proj_oil = Project(title="Oil Test", style="living_canvas", pencil=False)
    assert tasks.full_colour(proj_oil, sl) is True
    suffix_oil = tasks.style_suffix(proj_oil, sl, [])
    assert "oil painting impasto" in suffix_oil.lower()
    assert "chiaroscuro" in suffix_oil.lower()

    # 4. Image check prompt should permit natural background furniture/atmosphere
    chk_prompt = prompts.image_check(sl)
    assert "furniture" in chk_prompt.lower()
    assert "not reject an image simply because background furniture" in chk_prompt.lower()

