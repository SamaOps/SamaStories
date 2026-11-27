"""First real-GPU run: time every operation and estimate capacity, using invented example content only.

  GPU_BACKEND=hf_space HF_SPACE=org/space HF_TOKEN=... python -m scripts.gpu_smoke
  GPU_BACKEND=local GPU_URL=http://gpu:8080 GPU_TOKEN=... python -m scripts.gpu_smoke --pictures 4 --clips 2

Writes every picture and clip to scripts/smoke_out/<time>/ so you can look at them, plus timings.json.
No Claude calls and no real photos: the prompts are fixed and the "photo" is generated.
"""
import argparse
import io
import json
import math
import os
import time
from datetime import datetime, timezone
from PIL import Image, ImageDraw
from app import imaging
from app.ai.prompts import STYLE_TEXT, ALWAYS_EXCLUDE, MOTION_NEGATIVE
from app.config import get_settings
from app.gpu import gpu

MOMENTS = [  # from the invented "Green footprints" example
    "A long strip of brown paper running across a learning-room floor, paint pots and brushes laid along its edge, afternoon light from a window.",
    "A small girl crouched at the edge of the paper, studying a row of brushes, hands resting on her knees; seen from the side, face turned away.",
    "Close view of two small palms pressed onto brown paper, paint spreading into the creases of the fingers.",
    "A pair of chappals set aside on the floor; a small bare foot lifting from a tray of paint.",
    "From behind an adult's shoulder: the girl walking slowly along the paper, glancing back at a trail of footprints.",
    "The long painted sheet pinned to a wall, handprints and footprints, an empty floor below.",
]
MOTION = "Locked camera. Afternoon light slowly brightens across the paper; a faint breeze lifts one corner; the drawn texture stays."


def fake_photo() -> bytes:
    img = Image.new("RGB", (1200, 900), (205, 190, 160))
    d = ImageDraw.Draw(img)
    d.rectangle((80, 520, 1120, 760), fill=(160, 120, 80))
    for i in range(7):
        d.ellipse((150 + i * 130, 560, 230 + i * 130, 640), fill=(230, 200, 60) if i % 2 else (70, 110, 180))
    out = io.BytesIO()
    img.save(out, "JPEG")
    return out.getvalue()


def timed(fn, *a):
    t = time.time()
    out = fn(*a)
    return out, round(time.time() - t, 1)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pictures", type=int, default=3, help="text-to-image runs after the warm-up")
    ap.add_argument("--edits", type=int, default=1, help="photo-to-painting runs")
    ap.add_argument("--clips", type=int, default=1, help="image-to-video runs (the slow part)")
    ap.add_argument("--style", default="watercolor", choices=list(STYLE_TEXT))
    ap.add_argument("--story-cards", type=int, default=6)
    ap.add_argument("--story-animated", type=int, default=2)
    ap.add_argument("--quota-min", type=float, default=40.0, help="daily GPU minutes (ZeroGPU PRO: 40)")
    a = ap.parse_args(argv)

    out = os.path.join(os.path.dirname(__file__), "smoke_out", datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out, exist_ok=True)
    g = gpu()
    suffix = f". Style: {STYLE_TEXT[a.style]}; monochrome, black and white, no colour. {ALWAYS_EXCLUDE}."
    t: dict[str, list[float]] = {"warmup": [], "picture": [], "edit": [], "clip": []}
    print(f"Backend: {get_settings().gpu_backend}")

    first, s = timed(g.generate, MOMENTS[0] + suffix, [], 1)
    t["warmup"].append(s)
    open(os.path.join(out, "picture-0-warmup.png"), "wb").write(first)
    print(f"warm-up picture (includes model loading): {s}s")
    ref = [first]
    for i in range(a.pictures):
        img, s = timed(g.generate, MOMENTS[(i + 1) % len(MOMENTS)] + suffix, ref, 100 + i)
        t["picture"].append(s)
        open(os.path.join(out, f"picture-{i + 1}.png"), "wb").write(img)
        print(f"picture {i + 1}: {s}s")
    for i in range(a.edits):
        img, s = timed(g.edit, "Repaint this photo as a drawing. Keep the composition and objects; add nothing" + suffix, fake_photo(), ref, 200 + i)
        t["edit"].append(s)
        open(os.path.join(out, f"painted-{i + 1}.png"), "wb").write(img)
        print(f"painted photo {i + 1}: {s}s")
    still = imaging.to_png(imaging.fit(first, 704, 864))
    for i in range(a.clips):
        clip, s = timed(g.animate, still, MOTION, MOTION_NEGATIVE, 300 + i)
        t["clip"].append(s)
        open(os.path.join(out, f"clip-{i + 1}.mp4"), "wb").write(clip)
        print(f"clip {i + 1}: {s}s")

    avg = {k: (sum(v) / len(v) if v else None) for k, v in t.items()}
    pic = avg["picture"] or avg["warmup"] or 0
    clip = avg["clip"]
    # 1.2x pictures: one retry in five after a failed image check (an assumption; measure it in the pilot)
    story_s = 1.2 * a.story_cards * pic + (a.story_animated * clip if clip is not None else 0)
    est = {"seconds_per_picture": round(pic, 1), "seconds_per_clip": round(clip, 1) if clip is not None else None,
           "gpu_minutes_per_story": round(story_s / 60, 1),
           "stories_per_day_on_quota": math.floor(a.quota_min * 60 / story_s) if story_s else None,
           "assumptions": f"{a.story_cards} cards, {a.story_animated} animated, 20% of pictures remade, {a.quota_min} GPU min/day"}
    json.dump({"backend": get_settings().gpu_backend, "timings": t, "estimate": est}, open(os.path.join(out, "timings.json"), "w"), indent=2)
    print(json.dumps(est, indent=2))
    print(f"Look at the outputs in {out}")
    return est


if __name__ == "__main__":
    main()
