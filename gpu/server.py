"""GPU service: FLUX.2 [klein] 4B for pictures, Wan 2.2 TI2V-5B for motion. One job at a time per GPU.

Runs on an NVIDIA GPU (24 GB+ recommended; 16 GB with CPU_OFFLOAD=1, e.g. a free Kaggle or Colab T4), or on an
Apple Silicon Mac (DEVICE=mps; pictures take a minute or two each, motion is impractically slow on 16 GB).
Only the backend can call it (bearer token). See docs/FREE_GPU.md.
"""
import gc
import io
import os
import tempfile
import threading
import torch
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image

TOKEN = os.environ.get("GPU_TOKEN", "")
IMAGE_MODEL = os.environ.get("IMAGE_MODEL", "black-forest-labs/FLUX.2-klein-4B")      # Apache 2.0
VIDEO_MODEL = os.environ.get("VIDEO_MODEL", "Wan-AI/Wan2.2-TI2V-5B-Diffusers")        # Apache 2.0
IMAGE_STEPS = int(os.environ.get("IMAGE_STEPS", "4"))        # klein 4B is step-distilled
VIDEO_STEPS = int(os.environ.get("VIDEO_STEPS", "40"))
VIDEO_GUIDANCE = float(os.environ.get("VIDEO_GUIDANCE", "5.0"))
SWAP = os.environ.get("MODEL_SWAP", "1") == "1"              # keep only one model on the GPU (24 GB cards)
OFFLOAD = os.environ.get("CPU_OFFLOAD", "0") == "1"          # slower, but fits smaller cards (NVIDIA only)


def _device() -> str:
    want = os.environ.get("DEVICE", "auto")
    if want != "auto":
        return want
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


DEVICE = _device()
DTYPE = {"bfloat16": torch.bfloat16, "float16": torch.float16, "float32": torch.float32}[
    os.environ.get("DTYPE", "float32" if DEVICE == "cpu" else "bfloat16")]

app = FastAPI(title="Sama GPU worker")
LOCK = threading.Lock()
_pipes: dict[str, object] = {}


def _auth(authorization: str | None):
    if not TOKEN or authorization != f"Bearer {TOKEN}":
        raise HTTPException(401, "unauthorised")


def _place(pipe):
    if OFFLOAD and DEVICE == "cuda":
        pipe.enable_model_cpu_offload()
    else:
        pipe.to(DEVICE)
    if DEVICE == "mps":
        pipe.enable_attention_slicing()          # less memory on a Mac's shared RAM
    return pipe


def _free():
    gc.collect()
    if DEVICE == "cuda":
        torch.cuda.empty_cache()
    elif DEVICE == "mps":
        torch.mps.empty_cache()


def _gen(seed: int):
    return torch.Generator("cpu" if DEVICE == "mps" else DEVICE).manual_seed(seed)


def _get(kind: str):
    if kind in _pipes:
        return _pipes[kind]
    if SWAP:
        _pipes.clear()
        _free()
    if kind == "image":
        from diffusers import Flux2KleinPipeline
        _pipes[kind] = _place(Flux2KleinPipeline.from_pretrained(IMAGE_MODEL, torch_dtype=DTYPE))
    else:
        from diffusers import AutoencoderKLWan, WanImageToVideoPipeline
        vae = AutoencoderKLWan.from_pretrained(VIDEO_MODEL, subfolder="vae", torch_dtype=torch.float32)
        _pipes[kind] = _place(WanImageToVideoPipeline.from_pretrained(VIDEO_MODEL, vae=vae, torch_dtype=DTYPE))
    return _pipes[kind]


def _img(f: UploadFile | None) -> Image.Image | None:
    return Image.open(io.BytesIO(f.file.read())).convert("RGB") if f else None


@app.get("/health")
def health():
    return {"ok": True, "device": DEVICE, "cuda": torch.cuda.is_available(), "loaded": list(_pipes)}


@app.post("/v1/image")
def image(prompt: str = Form(...), seed: int = Form(0), width: int = Form(1152), height: int = Form(960),
          image: UploadFile | None = File(None), ref0: UploadFile | None = File(None), ref1: UploadFile | None = File(None),
          ref2: UploadFile | None = File(None), authorization: str | None = Header(None)):
    """Text-to-image, or an edit when `image` is sent. Extra refs carry the story's style (multi-reference)."""
    _auth(authorization)
    inputs = [x for x in (_img(image), _img(ref0), _img(ref1), _img(ref2)) if x is not None]
    width, height = width // 16 * 16, height // 16 * 16
    with LOCK:
        pipe = _get("image")
        g = _gen(seed)
        out = pipe(image=inputs or None, prompt=prompt, width=width, height=height,
                   num_inference_steps=IMAGE_STEPS, generator=g).images[0]
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png")


@app.post("/v1/video")
def video(image: UploadFile = File(...), prompt: str = Form(...), negative_prompt: str = Form(""), seed: int = Form(0),
          num_frames: int = Form(121), authorization: str | None = Header(None)):
    """Image-to-video starting from the approved picture. num_frames must be 4k+1; 121 frames = ~5 s at 24 fps."""
    _auth(authorization)
    from diffusers.utils import export_to_video
    still = _img(image)
    w, h = still.width // 32 * 32, still.height // 32 * 32
    still = still.resize((w, h))
    num_frames = max(5, (num_frames - 1) // 4 * 4 + 1)
    with LOCK:
        pipe = _get("video")
        g = _gen(seed)
        frames = pipe(image=still, prompt=prompt, negative_prompt=negative_prompt, height=h, width=w, num_frames=num_frames,
                      num_inference_steps=VIDEO_STEPS, guidance_scale=VIDEO_GUIDANCE, generator=g).frames[0]
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
        export_to_video(frames, f.name, fps=24)
        return Response(open(f.name, "rb").read(), media_type="video/mp4")
