"""One interface, three backends. The pipeline never knows where pixels are made.

  local     -> gpu/server.py on a GPU Sama controls (production)
  hf_space  -> hf_space/app.py on a private Hugging Face ZeroGPU Space (pilot)
  fake      -> no GPU at all: deterministic placeholders so the whole app runs on a laptop
"""
import io
import os
import subprocess
import tempfile
import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageOps
from .config import get_settings

IMAGE_W, IMAGE_H = 1152, 960          # 6:5, matches the postcard picture window
CLIP_FRAMES, CLIP_FPS = 121, 24       # Wan 2.2 TI2V-5B: 121 frames at 24 fps = ~5 s


class GPUError(Exception):
    pass


class LocalGPU:
    def __init__(self):
        s = get_settings()
        # Vercel service binding injects GPU_SERVICE_URL dynamically at runtime
        url = os.environ.get("GPU_SERVICE_URL") or s.gpu_url
        self.http = httpx.Client(base_url=url, timeout=s.gpu_timeout_s, headers={"Authorization": f"Bearer {s.gpu_token}"})

    def _post(self, path: str, data: dict, files: dict) -> bytes:
        try:
            r = self.http.post(path, data=data, files=files)
        except httpx.HTTPError as e:
            raise GPUError(f"GPU server unreachable: {e}")
        if r.status_code != 200:
            raise GPUError(f"GPU server error {r.status_code}: {r.text[:300]}")
        return r.content

    def generate(self, prompt: str, refs: list[bytes], seed: int, w: int = IMAGE_W, h: int = IMAGE_H) -> bytes:
        files = {f"ref{i}": (f"ref{i}.png", b, "image/png") for i, b in enumerate(refs[:3])}
        return self._post("/v1/image", {"prompt": prompt, "seed": seed, "width": w, "height": h}, files)

    def edit(self, prompt: str, photo: bytes, refs: list[bytes], seed: int, w: int = IMAGE_W, h: int = IMAGE_H) -> bytes:
        files = {"image": ("photo.jpg", photo, "image/jpeg")}
        files.update({f"ref{i}": (f"ref{i}.png", b, "image/png") for i, b in enumerate(refs[:2])})
        return self._post("/v1/image", {"prompt": prompt, "seed": seed, "width": w, "height": h}, files)

    def animate(self, image: bytes, prompt: str, negative: str, seed: int) -> bytes:
        return self._post("/v1/video", {"prompt": prompt, "negative_prompt": negative, "seed": seed, "num_frames": CLIP_FRAMES},
                          {"image": ("still.png", image, "image/png")})


class HFSpaceGPU:
    """Calls the Gradio endpoints defined in hf_space/app.py with Sama's own token (the Space should be private)."""
    def __init__(self):
        from gradio_client import Client
        s = get_settings()
        # Vercel service binding injects HF_SPACE_SERVICE_URL dynamically at runtime
        target = os.environ.get("HF_SPACE_SERVICE_URL") or s.hf_space
        self.client = Client(target, token=s.hf_token or None, verbose=False)

    def _tmp(self, data: bytes, suffix: str) -> str:
        f = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        f.write(data)
        f.close()
        return f.name

    def _call(self, api: str, *args) -> bytes:
        from gradio_client import handle_file
        try:
            args = [handle_file(a) if isinstance(a, str) and os.path.exists(a) else a for a in args]
            out = self.client.predict(*args, api_name=api)
        except Exception as e:  # gradio_client raises plain exceptions for quota/queue errors
            raise GPUError(f"Hugging Face Space error: {e}")
        path = out["video"] if isinstance(out, dict) and "video" in out else out
        with open(path, "rb") as fh:
            return fh.read()

    def generate(self, prompt, refs, seed, w=IMAGE_W, h=IMAGE_H):
        ref = self._tmp(refs[0], ".png") if refs else None
        return self._call("/generate", prompt, ref, seed, w, h)

    def edit(self, prompt, photo, refs, seed, w=IMAGE_W, h=IMAGE_H):
        ref = self._tmp(refs[0], ".png") if refs else None
        return self._call("/edit", prompt, self._tmp(photo, ".jpg"), ref, seed, w, h)

    def animate(self, image, prompt, negative, seed):
        return self._call("/animate", self._tmp(image, ".png"), prompt, negative, seed, CLIP_FRAMES)


class FakeGPU:
    """Placeholders that exercise the full pipeline (sizes, formats, film assembly) without a GPU."""
    def _paper(self, prompt: str, seed: int, base: Image.Image | None = None, w: int = IMAGE_W, h: int = IMAGE_H) -> bytes:
        IW, IH = w, h
        if base is not None:
            img = ImageOps.fit(base.convert("L"), (IW, IH)).filter(ImageFilter.FIND_EDGES)
            img = ImageOps.invert(img).convert("RGB")
        else:
            img = Image.new("RGB", (IW, IH), (241, 238, 230))
            d = ImageDraw.Draw(img)
            import random
            r = random.Random(seed)
            for _ in range(14):
                x, y, rw = r.randint(0, IW), r.randint(0, IH), r.randint(80, 320)
                g = r.randint(150, 215)
                d.ellipse((x - rw, y - rw // 2, x + rw, y + rw // 2), fill=(g, g - 4, g - 10))
            d.text((32, IH - 48), ("FAKE GPU: " + prompt)[:110], fill=(60, 60, 60))
        out = io.BytesIO()
        img.save(out, "PNG")
        return out.getvalue()

    def generate(self, prompt, refs, seed, w=IMAGE_W, h=IMAGE_H):
        return self._paper(prompt, seed, w=w, h=h)

    def edit(self, prompt, photo, refs, seed, w=IMAGE_W, h=IMAGE_H):
        return self._paper(prompt, seed, Image.open(io.BytesIO(photo)), w=w, h=h)

    def animate(self, image, prompt, negative, seed):
        try:
            with tempfile.TemporaryDirectory() as d:
                src = os.path.join(d, "s.png")
                open(src, "wb").write(image)
                out = os.path.join(d, "c.mp4")
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", src, "-t", "5", "-r", str(CLIP_FPS),
                                "-vf", "scale=704:1280:force_original_aspect_ratio=increase,crop=704:1280,zoompan=z='1+0.0008*on':d=1:s=704x1280:fps=24",
                                "-pix_fmt", "yuv420p", out], check=True)
                return open(out, "rb").read()
        except (FileNotFoundError, PermissionError, subprocess.SubprocessError):
            # Fallback when ffmpeg binary is not installed locally
            return b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2avc1mp41\x00\x00\x00\x08free\x00\x00\x00\x00mdat" + b"\x00" * 1024


class NvidiaFluxGPU:
    """NVIDIA NIM hosted FLUX image generation (FLUX 3 Image Klein by Black Forest Labs)."""

    def __init__(self):
        s = get_settings()
        self.api_key = (s.nvidia_api_key or os.environ.get("NVIDIA_API_KEY", "")).strip()
        self.url = (s.nvidia_invoke_url or os.environ.get("NVIDIA_INVOKE_URL", "")).strip() or \
                   "https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux-3-image-klein"
        self.cosmos_api_key = (s.cosmos_api_key or os.environ.get("COSMOS_API_KEY", "")).strip() or self.api_key
        self.cosmos_url = (s.cosmos_invoke_url or os.environ.get("COSMOS_INVOKE_URL", "")).strip() or \
                          "https://ai.api.nvidia.com/v1/cosmos/nvidia/cosmos3-nano"

    def _calc_dims(self, target_w: int, target_h: int) -> tuple[int, int]:
        """Compute dimensions adhering to NVIDIA NIM constraints:
        - 512 <= w, h <= 1568
        - multiple of 16
        - w * h <= 1,062,400 pixels
        - preserves aspect ratio proportionally
        """
        import math
        max_pixels = 1062400
        cur_pixels = target_w * target_h
        if cur_pixels > max_pixels:
            scale = math.sqrt(max_pixels / cur_pixels) * 0.995
            target_w = int(target_w * scale)
            target_h = int(target_h * scale)

        w = max(512, min(1568, (target_w // 16) * 16))
        h = max(512, min(1568, (target_h // 16) * 16))
        while w * h > max_pixels:
            if w >= h and w > 512:
                w -= 16
            elif h > 512:
                h -= 16
            else:
                break
        return w, h

    def _extract_image_bytes(self, data: dict) -> bytes | None:
        """Extract decoded image bytes from diverse NVIDIA NIM response structures."""
        import base64
        # 1. artifacts format: {"artifacts": [{"base64": "..."}]}
        artifacts = data.get("artifacts") or []
        if artifacts and isinstance(artifacts, list):
            first = artifacts[0]
            if isinstance(first, dict) and "base64" in first:
                return base64.b64decode(first["base64"])
        # 2. OpenAI / GenAI format: {"data": [{"b64_json": "..."}]}
        if "data" in data and isinstance(data["data"], list) and data["data"]:
            first = data["data"][0]
            if isinstance(first, dict):
                b64 = first.get("b64_json") or first.get("base64")
                if b64:
                    return base64.b64decode(b64)
        # 3. direct image or images key: {"image": "..."} or {"images": ["..."]}
        if "image" in data and isinstance(data["image"], str):
            val = data["image"]
            if "," in val:
                val = val.split(",", 1)[1]
            return base64.b64decode(val)
        if "images" in data and isinstance(data["images"], list) and data["images"]:
            val = data["images"][0]
            if isinstance(val, str):
                if "," in val:
                    val = val.split(",", 1)[1]
                return base64.b64decode(val)
        if "b64_json" in data and isinstance(data["b64_json"], str):
            return base64.b64decode(data["b64_json"])
        return None

    def generate(self, prompt: str, refs: list[bytes], seed: int, w: int = IMAGE_W, h: int = IMAGE_H) -> bytes:
        api_key = self.api_key or os.environ.get("NVIDIA_API_KEY", "").strip()
        if not api_key:
            return FakeGPU().generate(prompt, refs, seed, w=w, h=h)

        clean_prompt = prompt.replace("\n", " ").strip()
        if len(clean_prompt) > 2000:
            clean_prompt = clean_prompt[:2000]

        nw, nh = self._calc_dims(w, h)
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        payload = {
            "prompt": clean_prompt,
            "width": nw,
            "height": nh,
            "steps": int(os.environ.get("FLUX_STEPS", "30")),
            "cfg_scale": float(os.environ.get("FLUX_CFG_SCALE", "3.5")),
        }
        if seed is not None:
            payload["seed"] = int(seed) % (2**31 - 1)

        try:
            r = httpx.post(self.url, headers=headers, json=payload, timeout=120.0)
            if r.status_code == 200:
                data = r.json()
                img_bytes = self._extract_image_bytes(data)
                if img_bytes:
                    img = Image.open(io.BytesIO(img_bytes))
                    if img.size != (w, h):
                        img = img.resize((w, h), Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    img.save(buf, format="PNG")
                    return buf.getvalue()
            raise GPUError(f"NVIDIA API error {r.status_code}: {r.text[:300]}")
        except httpx.HTTPError as e:
            raise GPUError(f"NVIDIA API request failed: {e}")
        except Exception as e:
            if isinstance(e, GPUError):
                raise
            raise GPUError(f"Image processing error: {e}")

    def edit(self, prompt: str, photo: bytes, refs: list[bytes], seed: int, w: int = IMAGE_W, h: int = IMAGE_H) -> bytes:
        """Repaint or condition image generation using FLUX 3 Image Klein NIM."""
        import base64
        api_key = self.api_key or os.environ.get("NVIDIA_API_KEY", "").strip()
        if not api_key:
            return FakeGPU().edit(prompt, photo, refs, seed, w=w, h=h)

        clean_prompt = prompt.replace("\n", " ").strip()
        if len(clean_prompt) > 2000:
            clean_prompt = clean_prompt[:2000]

        nw, nh = self._calc_dims(w, h)
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

        # Encode photo/reference as base64 data URI if available
        data_uri = None
        source_bytes = photo or (refs[0] if refs else None)
        if source_bytes:
            try:
                src_im = Image.open(io.BytesIO(source_bytes)).convert("RGB")
                src_im = ImageOps.fit(src_im, (nw, nh), method=Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                src_im.save(buf, format="JPEG", quality=85)
                b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
                data_uri = f"data:image/jpeg;base64,{b64}"
            except Exception:
                pass

        payload = {
            "prompt": clean_prompt,
            "width": nw,
            "height": nh,
            "steps": int(os.environ.get("FLUX_STEPS", "30")),
            "cfg_scale": float(os.environ.get("FLUX_CFG_SCALE", "3.5")),
        }
        if seed is not None:
            payload["seed"] = int(seed) % (2**31 - 1)
        if data_uri:
            payload["image"] = [data_uri]

        try:
            r = httpx.post(self.url, headers=headers, json=payload, timeout=120.0)
            # If the endpoint rejected the image parameter (e.g. preview NIM constraint), fallback to text-to-image
            if r.status_code in (400, 422) and "image" in payload:
                payload.pop("image")
                r = httpx.post(self.url, headers=headers, json=payload, timeout=120.0)

            if r.status_code == 200:
                data = r.json()
                img_bytes = self._extract_image_bytes(data)
                if img_bytes:
                    img = Image.open(io.BytesIO(img_bytes))
                    if img.size != (w, h):
                        img = img.resize((w, h), Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    img.save(buf, format="PNG")
                    return buf.getvalue()
            raise GPUError(f"NVIDIA API error {r.status_code}: {r.text[:300]}")
        except httpx.HTTPError as e:
            raise GPUError(f"NVIDIA API request failed: {e}")
        except Exception as e:
            if isinstance(e, GPUError):
                raise
            raise GPUError(f"Image processing error: {e}")

    def animate(self, image: bytes, prompt: str, negative: str, seed: int) -> bytes:
        """Generate animated video clip from a postcard still using NVIDIA Cosmos3 Nano (image2video).
        Falls back smoothly to local synthesis if Cosmos3 is unavailable or offline.
        """
        import base64
        import logging
        logger = logging.getLogger("sama.gpu")
        cosmos_key = (self.cosmos_api_key or os.environ.get("COSMOS_API_KEY", "")).strip() or self.api_key
        if cosmos_key and self.cosmos_url:
            try:
                img_obj = Image.open(io.BytesIO(image))
                jpeg_buf = io.BytesIO()
                img_obj.convert("RGB").save(jpeg_buf, format="JPEG", quality=90)
                b64_img = base64.b64encode(jpeg_buf.getvalue()).decode("utf-8")
                data_uri = f"data:image/jpeg;base64,{b64_img}"

                clean_prompt = prompt.replace("\n", " ").strip()
                if len(clean_prompt) > 1000:
                    clean_prompt = clean_prompt[:1000]

                payload = {
                    "model_mode": "image2video",
                    "prompt": clean_prompt,
                    "input_reference": data_uri,
                    "resolution": "480_9_16",
                    "num_frames": CLIP_FRAMES,
                    "num_inference_steps": 35,
                    "fps": CLIP_FPS,
                    "seed": seed,
                }
                headers = {
                    "Authorization": f"Bearer {cosmos_key}",
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                }
                r = httpx.post(self.cosmos_url, headers=headers, json=payload, timeout=180.0)
                if r.status_code == 200:
                    body = r.json()
                    if isinstance(body, dict) and "b64_video" in body:
                        video_bytes = base64.b64decode(body["b64_video"])
                        if len(video_bytes) > 1000:
                            return video_bytes
                logger.warning("Cosmos3 Nano API response %s: %s; falling back to local clip animator",
                               r.status_code, r.text[:200])
            except Exception as e:
                logger.warning("Cosmos3 Nano invocation failed (%s); falling back to local animator", e)

        return FakeGPU().animate(image, prompt, negative, seed)


class CloudFluxGPU(NvidiaFluxGPU):
    """Backwards-compatible alias for cloud FLUX generation, using NVIDIA NIM when available."""
    def generate(self, prompt: str, refs: list[bytes], seed: int, w: int = IMAGE_W, h: int = IMAGE_H) -> bytes:
        api_key = self.api_key or os.environ.get("NVIDIA_API_KEY", "").strip()
        if api_key:
            return super().generate(prompt, refs, seed, w=w, h=h)
        # Fallback to Pollinations if no NVIDIA API key is configured
        import urllib.parse
        clean_prompt = prompt.replace("\n", " ").strip()
        encoded = urllib.parse.quote(clean_prompt)
        url = f"https://image.pollinations.ai/prompt/{encoded}?width={w}&height={h}&seed={seed}&model=flux&nologo=true"
        try:
            r = httpx.get(url, timeout=120.0, follow_redirects=True)
            if r.status_code == 200 and len(r.content) > 5000:
                img = Image.open(io.BytesIO(r.content))
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                return buf.getvalue()
        except Exception:
            pass
        return FakeGPU().generate(prompt, refs, seed, w=w, h=h)


_backend = None


def gpu():
    global _backend
    if _backend is None:
        s = get_settings()
        kind = s.gpu_backend
        backends = {
            "local": LocalGPU,
            "hf_space": HFSpaceGPU,
            "fake": FakeGPU,
            "nvidia_flux": NvidiaFluxGPU,
            "nvidia": NvidiaFluxGPU,
            "cloud_flux": NvidiaFluxGPU,
        }
        _backend = backends.get(kind, FakeGPU)()
    return _backend
