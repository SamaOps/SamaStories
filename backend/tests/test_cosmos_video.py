import base64
import io
import pytest
from unittest.mock import patch, MagicMock
from PIL import Image

from app.config import get_settings
from app.gpu import NvidiaFluxGPU, FakeGPU, CLIP_FRAMES, CLIP_FPS


def _create_sample_png():
    img = Image.new("RGB", (704, 1280), color=(200, 150, 100))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_cosmos_config():
    settings = get_settings()
    assert hasattr(settings, "cosmos_api_key")
    assert hasattr(settings, "cosmos_invoke_url")
    assert "cosmos3-nano" in settings.cosmos_invoke_url


def test_cosmos_video_generation_success():
    fake_mp4_bytes = b"\x00\x00\x00 ftypisom" + b"x" * 1500
    fake_b64 = base64.b64encode(fake_mp4_bytes).decode("utf-8")

    captured_requests = []

    def mock_post(url, headers=None, json=None, timeout=None):
        captured_requests.append({"url": url, "headers": headers, "json": json})
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"b64_video": fake_b64}
        return resp

    gpu = NvidiaFluxGPU()
    gpu.cosmos_api_key = "nvapi-test-key"
    gpu.cosmos_url = "https://ai.api.nvidia.com/v1/cosmos/nvidia/cosmos3-nano"

    sample_img = _create_sample_png()

    with patch("httpx.post", side_effect=mock_post):
        result = gpu.animate(sample_img, "Gentle camera pan across the courtyard", "blur", seed=42)

    assert result == fake_mp4_bytes
    assert len(captured_requests) == 1
    req = captured_requests[0]
    assert req["url"] == "https://ai.api.nvidia.com/v1/cosmos/nvidia/cosmos3-nano"
    assert req["headers"]["Authorization"] == "Bearer nvapi-test-key"
    payload = req["json"]
    assert payload["model_mode"] == "image2video"
    assert payload["prompt"] == "Gentle camera pan across the courtyard"
    assert payload["input_reference"].startswith("data:image/jpeg;base64,")
    assert payload["resolution"] == "480_9_16"
    assert payload["num_frames"] == CLIP_FRAMES
    assert payload["fps"] == CLIP_FPS
    assert payload["num_inference_steps"] == 35
    assert payload["seed"] == 42


def test_cosmos_video_fallback_on_error():
    captured_requests = []

    def mock_post(url, headers=None, json=None, timeout=None):
        captured_requests.append({"url": url})
        resp = MagicMock()
        resp.status_code = 503
        resp.text = "Service temporarily unavailable"
        return resp

    gpu = NvidiaFluxGPU()
    gpu.cosmos_api_key = "nvapi-test-key"

    sample_img = _create_sample_png()

    with patch("httpx.post", side_effect=mock_post), \
         patch.object(FakeGPU, "animate", return_value=b"fallback_mp4") as mock_fake:
        result = gpu.animate(sample_img, "A quiet drift", "blur", seed=10)

    assert result == b"fallback_mp4"
    mock_fake.assert_called_once()
