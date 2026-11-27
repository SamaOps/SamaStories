import base64
import io
import pytest
from PIL import Image
from unittest.mock import patch, MagicMock
from app.gpu import NvidiaFluxGPU, GPUError, gpu
from app.config import get_settings


def test_calc_dims():
    backend = NvidiaFluxGPU()
    # Test typical postcard dimensions: 1152 x 960
    w, h = backend._calc_dims(1152, 960)
    assert w % 16 == 0
    assert h % 16 == 0
    assert 512 <= w <= 1568
    assert 512 <= h <= 1568
    assert w * h <= 1062400

    # Test edge values
    w_min, h_min = backend._calc_dims(200, 300)
    assert w_min == 512
    assert h_min == 512

    w_max, h_max = backend._calc_dims(2000, 2000)
    assert w_max % 16 == 0
    assert h_max % 16 == 0
    assert w_max * h_max <= 1062400


def test_nvidia_generate_mock():
    backend = NvidiaFluxGPU()
    backend.api_key = "test-key"

    # Create a small dummy image in JPEG base64
    img = Image.new("RGB", (64, 64), (200, 100, 50))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    fake_b64 = base64.b64encode(buf.getvalue()).decode()

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"artifacts": [{"base64": fake_b64, "finishReason": "SUCCESS"}]}

    with patch("httpx.post", return_value=mock_resp) as mock_post:
        res = backend.generate("A sunny afternoon", [], 42, w=1152, h=960)
        assert mock_post.called
        headers = mock_post.call_args[1]["headers"]
        assert headers["Authorization"] == "Bearer test-key"
        payload = mock_post.call_args[1]["json"]
        assert payload["prompt"] == "A sunny afternoon"
        assert payload["steps"] in (30, 50)
        assert "image" not in payload

        # Check output is PNG and resized to target (1152, 960)
        res_img = Image.open(io.BytesIO(res))
        assert res_img.format == "PNG"
        assert res_img.size == (1152, 960)


def test_nvidia_api_error_handling():
    backend = NvidiaFluxGPU()
    backend.api_key = "test-key"

    mock_resp = MagicMock()
    mock_resp.status_code = 500
    mock_resp.text = "Internal Server Error"

    with patch("httpx.post", return_value=mock_resp):
        with pytest.raises(GPUError) as exc_info:
            backend.generate("A scene", [], 42)
        assert "NVIDIA API error 500" in str(exc_info.value)


def test_nvidia_extract_image_bytes():
    backend = NvidiaFluxGPU()
    raw = b"png-bytes-here"
    b64 = base64.b64encode(raw).decode()

    # artifacts format
    assert backend._extract_image_bytes({"artifacts": [{"base64": b64}]}) == raw
    # data/b64_json format
    assert backend._extract_image_bytes({"data": [{"b64_json": b64}]}) == raw
    # image string format
    assert backend._extract_image_bytes({"image": f"data:image/png;base64,{b64}"}) == raw
    # images list format
    assert backend._extract_image_bytes({"images": [b64]}) == raw


def test_nvidia_edit_with_image_conditioning():
    backend = NvidiaFluxGPU()
    backend.api_key = "test-key"

    # Dummy source photo
    photo = Image.new("RGB", (64, 64), (10, 20, 30))
    pbuf = io.BytesIO()
    photo.save(pbuf, format="JPEG")
    photo_bytes = pbuf.getvalue()

    # Dummy response
    resp_img = Image.new("RGB", (64, 64), (200, 100, 50))
    rbuf = io.BytesIO()
    resp_img.save(rbuf, format="PNG")
    fake_b64 = base64.b64encode(rbuf.getvalue()).decode()

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"artifacts": [{"base64": fake_b64}]}

    with patch("httpx.post", return_value=mock_resp) as mock_post:
        res = backend.edit("Repaint in oil", photo_bytes, [], 99, w=1152, h=960)
        assert mock_post.called
        payload = mock_post.call_args[1]["json"]
        assert "image" in payload
        assert isinstance(payload["image"], list)
        assert payload["image"][0].startswith("data:image/jpeg;base64,")
        assert payload["seed"] == 99


def test_nvidia_edit_fallback_when_image_rejected():
    backend = NvidiaFluxGPU()
    backend.api_key = "test-key"

    photo = Image.new("RGB", (32, 32), (0, 0, 0))
    pbuf = io.BytesIO()
    photo.save(pbuf, format="JPEG")
    photo_bytes = pbuf.getvalue()

    resp_img = Image.new("RGB", (32, 32), (255, 255, 255))
    rbuf = io.BytesIO()
    resp_img.save(rbuf, format="PNG")
    fake_b64 = base64.b64encode(rbuf.getvalue()).decode()

    # First call fails with 422 Unprocessable Entity (image not supported by endpoint)
    r_fail = MagicMock(status_code=422, text="Preview NIM does not support image conditioning")
    # Second call succeeds
    r_ok = MagicMock(status_code=200, json=lambda: {"artifacts": [{"base64": fake_b64}]})

    with patch("httpx.post", side_effect=[r_fail, r_ok]) as mock_post:
        res = backend.edit("Repaint in oil", photo_bytes, [], 123, w=1152, h=960)
        assert mock_post.call_count == 2
        # Second call should not have "image"
        assert "image" not in mock_post.call_args_list[1][1]["json"]

