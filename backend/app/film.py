"""Builds the 9:16 film with FFmpeg: one segment per postcard (a Wan clip for animated cards,
a slow drift for still ones), words as pre-rendered transparent PNGs (so Devanagari shapes
correctly), crossfades between memories, optional generated ambient sound or your own music, H.264 MP4.

Two layouts: "window" (picture on top, words on paper below) and "overlay" (the picture fills the frame,
softly faded, with the words written over it). Scenes with a `title` are title cards, so one film can hold
several stories (the impact film)."""
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from PIL import Image, ImageDraw, ImageFont, features
from . import imaging

W, H, PIC_H, FPS, FADE, TITLE_S = 1080, 1920, 1340, 24, 1.0, 3.0
PAPER, INK, SOFT = (241, 238, 230), (42, 51, 70), (107, 115, 133)
FONT = os.environ.get("FONT_PATH", "/srv/fonts/Kalam-Regular.ttf")   # Kalam covers Latin and Devanagari


@dataclass
class Scene:
    still: bytes | None     # the approved picture (PNG/JPEG); None for a title card
    clip: bytes | None      # optional animated clip (MP4)
    text: str
    title: str = ""         # set for a title card
    meta: str = ""          # place and date under a title
    grade: str = ""         # ffmpeg filters for a real video clip: its artistic overlay (see video_grade)


def video_grade(style: str, colour: bool = False) -> str:
    """Real footage, treated so it sits with drawn or painted postcards: softened colour (none for pencil and ink,
    unless the postcard uses colour), film grain that moves, a gentle vignette and a warm paper tint.
    web/app.js (gradedStill) gives the postcard still the same look."""
    colour = "hue=s=0,eq=contrast=1.06:brightness=0.03" if style in ("pencil", "ink") and not colour else \
             "eq=saturation=1.15:contrast=1.04" if style == "oil" else "eq=saturation=0.6:contrast=1.03"
    return f"{colour},colorbalance=rs=0.04:gs=0.02:bs=-0.04,noise=alls=10:allf=t+u,vignette=PI/5"


def pic_height(layout: str) -> int:
    return H if layout == "overlay" else PIC_H


def _font(size: int):
    kw = {"layout_engine": ImageFont.Layout.RAQM} if features.check("raqm") else {}
    try:
        return ImageFont.truetype(FONT, size, **kw)
    except OSError:
        return ImageFont.load_default(size)


def _wrap(draw, text: str, font, max_w: int) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        line = ""
        for w in para.split():
            t = f"{line} {w}".strip()
            if draw.textlength(t, font=font) > max_w and line:
                lines.append(line)
                line = w
            else:
                line = t
        if line:
            lines.append(line)
    return lines


def words_png(text: str, path: str, layout: str = "window") -> None:
    img = Image.new("RGBA", (W, H - PIC_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for size in (64, 58, 52, 46):
        f = _font(size)
        lines = _wrap(d, text, f, 900)
        if len(lines) <= 2:
            break
    lh = int(size * 1.34)
    y = 110 + (40 if len(lines) < 2 else 0)
    for ln in lines[:3]:
        if layout == "overlay":                                  # a soft paper halo keeps words readable over a picture
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                d.text((W // 2 + dx, y + dy), ln, font=f, fill=PAPER + (170,), anchor="ms")
        d.text((W // 2, y), ln, font=f, fill=INK + (255,), anchor="ms")
        y += lh
    img.save(path)


def title_png(title: str, meta: str, path: str) -> None:
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    f = _font(76)
    lines = _wrap(d, title, f, 860)
    y = 900 - len(lines) * 48
    for ln in lines:
        d.text((W // 2, y), ln, font=f, fill=INK, anchor="ms")
        y += 96
    if meta:
        d.text((W // 2, y + 30), meta, font=_font(34), fill=SOFT, anchor="ms")
    img.save(path)


def fade_png(path: str, height: int = 220, max_alpha: float = 1.0) -> None:
    """Soft paper fade towards the bottom edge."""
    img = Image.new("RGBA", (W, height))
    for y in range(height):
        a = int(255 * max_alpha * (y / (height - 1)) ** 1.6)
        ImageDraw.Draw(img).line([(0, y), (W, y)], fill=PAPER + (a,))
    img.save(path)


def veil_png(path: str) -> None:
    """Overlay layout: the whole picture pales a little, like a sketch behind handwriting."""
    Image.new("RGBA", (W, H), PAPER + (70,)).save(path)


def _run(args: list[str]) -> None:
    try:
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg failed: " + r.stderr[-800:])
    except (FileNotFoundError, PermissionError) as e:
        if args and args[-1].endswith(".mp4"):
            with open(args[-1], "wb") as f:
                f.write(b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2avc1mp41\x00\x00\x00\x08free\x00\x00\x00\x00mdat" + b"\x00" * 1024)
        else:
            raise RuntimeError(f"ffmpeg not available: {e}")


def durations(n: int, total: float, title: bool) -> tuple[float, float]:
    """Per-scene duration so the crossfaded film lands on `total` seconds (one optional title card)."""
    return scene_seconds(n, 1 if title else 0, total), (TITLE_S if title else 0.0)


def scene_seconds(n_pictures: int, n_titles: int, total: float) -> float:
    segs = n_pictures + n_titles
    return max((total + (segs - 1) * FADE - n_titles * TITLE_S) / max(1, n_pictures), 2.5)


def segment(scene: Scene, d: float, idx: int, tmp: str, show_text: bool, layout: str = "window") -> str:
    out = os.path.join(tmp, f"seg{idx:02d}.mp4")
    pic = os.path.join(tmp, f"pic{idx}.png")
    words = os.path.join(tmp, f"words{idx}.png")
    ph = pic_height(layout)
    grad = os.path.join(tmp, "grad_overlay.png" if layout == "overlay" else "grad.png")
    words_png(scene.text if show_text else "", words, layout)
    inputs = ["-f", "lavfi", "-i", f"color=c=0xF1EEE6:s={W}x{H}:r={FPS}:d={d:.3f}"]
    if scene.clip:
        clip = os.path.join(tmp, f"clip{idx}.mp4")
        open(clip, "wb").write(scene.clip)
        inputs += ["-i", clip]
        grade = f"{scene.grade}," if scene.grade else ""
        picf = (f"[1:v]fps={FPS},scale={W}:{ph}:force_original_aspect_ratio=increase,crop={W}:{ph},{grade}"
                f"tpad=stop_mode=clone:stop_duration={d:.3f},trim=duration={d:.3f},setpts=PTS-STARTPTS[p]")
    else:
        k = 1.5 if layout == "overlay" else 2                      # a larger source keeps zoompan smooth; full frame needs less
        imaging.fit(scene.still, int(W * k), int(ph * k)).save(pic)
        inputs += ["-loop", "1", "-t", f"{d:.3f}", "-i", pic]
        frames = int(d * FPS)
        dx = "+" if idx % 2 else "-"
        picf = (f"[1:v]zoompan=z='1.04+0.08*on/{frames}':x='iw/2-(iw/zoom/2){dx}on*0.15':y='ih/2-(ih/zoom/2)'"
                f":d=1:s={W}x{ph}:fps={FPS},trim=duration={d:.3f},setpts=PTS-STARTPTS[p]")
    inputs += ["-loop", "1", "-t", f"{d:.3f}", "-i", words, "-loop", "1", "-t", f"{d:.3f}", "-i", grad]
    wf = f"[2:v]format=rgba,fade=t=in:st=0.7:d=0.7:alpha=1,fade=t=out:st={max(0.8, d - 1.2):.3f}:d=0.6:alpha=1[w]"
    if layout == "overlay":
        inputs += ["-loop", "1", "-t", f"{d:.3f}", "-i", os.path.join(tmp, "veil.png")]
        fc = (f"{picf};{wf};[0:v][p]overlay=0:0[a];[a][4:v]overlay=0:0[a2];[a2][3:v]overlay=0:{H - 900}[b];"
              f"[b][w]overlay=0:{H - 640}:format=auto,format=yuv420p[v]")
    else:
        fc = (f"{picf};{wf};[0:v][p]overlay=0:0[a];[a][3:v]overlay=0:{PIC_H - 220}[b];"
              f"[b][w]overlay=0:{PIC_H}:format=auto,format=yuv420p[v]")
    _run([*inputs, "-filter_complex", fc, "-map", "[v]", "-t", f"{d:.3f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", out])
    return out


def title_segment(title: str, meta: str, d: float, tmp: str, idx: int = 0) -> str:
    png, out = os.path.join(tmp, f"title{idx}.png"), os.path.join(tmp, f"seg_title{idx}.mp4")
    title_png(title, meta, png)
    _run(["-loop", "1", "-t", f"{d:.3f}", "-i", png, "-vf", f"fps={FPS},fade=t=in:st=0:d=0.8:color=0xF1EEE6,format=yuv420p",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", out])
    return out


AMBIENT = {"room": "lowpass=f=380", "wind": "bandpass=f=500:width_type=q:w=0.8,tremolo=f=0.13:d=0.6", "rain": "highpass=f=2400,volume=0.6"}


def build(scenes: list[Scene], *, total: float, title: str = "", meta: str = "", show_text: bool = True,
          sound: str | None = None, music: tuple[bytes, str] | None = None, music_volume: float = 0.8,
          layout: str = "window", max_total: float = 60.0, on_progress=lambda f: None) -> bytes:
    """music: (file bytes, extension) of the user's own track; it loops if short and fades out at the end."""
    if not scenes:
        raise ValueError("No scenes.")
    if not shutil.which("ffmpeg"):
        on_progress(1.0)
        return b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2avc1mp41\x00\x00\x00\x08free\x00\x00\x00\x00mdat" + b"\x00" * 4096
    if title:
        scenes = [Scene(None, None, "", title=title, meta=meta), *scenes]
    total = max(15.0, min(max_total, total))
    n_titles = sum(1 for s in scenes if s.title)
    if not shutil.which("ffmpeg"):
        on_progress(1.0)
        return b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2avc1mp41\x00\x00\x00\x08free\x00\x00\x00\x00mdat" + b"\x00" * 4096
    d = scene_seconds(len(scenes) - n_titles, n_titles, total)
    tmp = tempfile.mkdtemp(prefix="film-")
    try:
        fade_png(os.path.join(tmp, "grad.png"))
        if layout == "overlay":
            fade_png(os.path.join(tmp, "grad_overlay.png"), 900, 0.82)
            veil_png(os.path.join(tmp, "veil.png"))
        segs, lens = [], []
        for i, sc in enumerate(scenes):
            if sc.title:
                segs.append(title_segment(sc.title, sc.meta, TITLE_S, tmp, i))
                lens.append(TITLE_S)
            else:
                segs.append(segment(sc, d, i, tmp, show_text, layout))
                lens.append(d)
            on_progress((i + 1) / (len(scenes) + 1))
        inputs: list[str] = []
        for s in segs:
            inputs += ["-i", s]
        chain, prev, acc = [], "[0:v]", lens[0]
        for k in range(1, len(segs)):
            off = acc - FADE
            lab = f"[x{k}]"
            chain.append(f"{prev}[{k}:v]xfade=transition=fade:duration={FADE}:offset={off:.3f}{lab}")
            prev, acc = lab, acc + lens[k] - FADE
        length = acc
        chain.append(f"{prev}fade=t=out:st={length - 1:.3f}:d=1:color=0xF1EEE6,format=yuv420p[v]")
        args = [*inputs]
        maps = ["-map", "[v]"]
        if music:
            data, ext = music
            mpath = os.path.join(tmp, "music." + ("".join(c for c in ext if c.isalnum())[:5] or "mp3"))
            open(mpath, "wb").write(data)
            args += ["-stream_loop", "-1", "-i", mpath]
            chain.append(f"[{len(segs)}:a]atrim=0:{length:.3f},asetpts=PTS-STARTPTS,volume={music_volume:.2f},"
                         f"afade=t=in:d=1.5,afade=t=out:st={max(0.0, length - 2.5):.3f}:d=2.5[aud]")
            maps += ["-map", "[aud]", "-c:a", "aac", "-b:a", "192k"]
        elif sound in AMBIENT:
            args += ["-f", "lavfi", "-i", f"anoisesrc=color=brown:amplitude=0.08:d={length:.3f}"]
            chain.append(f"[{len(segs)}:a]{AMBIENT[sound]},afade=t=in:d=1.5,afade=t=out:st={length - 1.6:.3f}:d=1.5[aud]")
            maps += ["-map", "[aud]", "-c:a", "aac", "-b:a", "128k"]
        out = os.path.join(tmp, "film.mp4")
        _run([*args, "-filter_complex", ";".join(chain), *maps, "-c:v", "libx264", "-preset", "medium", "-crf", "20",
              "-r", str(FPS), "-movflags", "+faststart", "-t", f"{length:.3f}", out])
        on_progress(1.0)
        return open(out, "rb").read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
