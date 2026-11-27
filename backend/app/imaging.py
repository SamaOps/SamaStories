"""Server-side image hygiene: re-encode (drops EXIF/GPS/camera data), apply blurs, greyscale, sizing."""
import io
from PIL import Image, ImageOps, ImageFilter

MAX_SIDE = 2048


def clean(data: bytes, max_side: int = MAX_SIDE) -> tuple[bytes, int, int]:
    """Decode, honour orientation, drop every metadata block, re-encode as JPEG."""
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((max_side, max_side))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=90, optimize=True)        # no exif= argument: nothing is carried over
    return out.getvalue(), img.width, img.height


def apply_blurs(data: bytes, rects: list[dict]) -> bytes:
    """Rects are normalised {x,y,w,h} in 0..1. Pixelate then blur so faces can't be recovered."""
    if not rects:
        return data
    img = Image.open(io.BytesIO(data)).convert("RGB")
    W, H = img.size
    for r in rects:
        x0, y0 = int(max(0, r["x"]) * W), int(max(0, r["y"]) * H)
        x1, y1 = int(min(1, r["x"] + r["w"]) * W), int(min(1, r["y"] + r["h"]) * H)
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        region = img.crop((x0, y0, x1, y1))
        f = max(6, min(region.size) // 10)
        small = region.resize((max(1, region.width // f), max(1, region.height // f)), Image.BILINEAR)
        region = small.resize(region.size, Image.BILINEAR).filter(ImageFilter.GaussianBlur(radius=max(4, f // 2)))
        img.paste(region, (x0, y0))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=90)
    return out.getvalue()


def greyscale(data: bytes) -> bytes:
    img = Image.open(io.BytesIO(data)).convert("L").convert("RGB")
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def fit(data: bytes, w: int, h: int) -> Image.Image:
    """Cover-crop to an exact size."""
    img = Image.open(io.BytesIO(data)).convert("RGB")
    return ImageOps.fit(img, (w, h), Image.LANCZOS)


def to_png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def downscale_jpeg(data: bytes, max_side: int = 1280) -> bytes:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((max_side, max_side))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()
